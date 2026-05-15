import asyncio
import json
import os
import re
import subprocess
import time
from collections import deque

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI()
app.mount("/static", StaticFiles(directory="/app/static"), name="static")

history = deque(maxlen=120)
tegra_data = {}


def parse_tegrastats(line):
    data = {"ts": time.time()}

    ram = re.search(r"RAM (\d+)/(\d+)MB", line)
    if ram:
        data["ram_used"] = int(ram.group(1))
        data["ram_total"] = int(ram.group(2))

    swap = re.search(r"SWAP (\d+)/(\d+)MB", line)
    if swap:
        data["swap_used"] = int(swap.group(1))
        data["swap_total"] = int(swap.group(2))

    cpus = re.findall(r"(\d+)%@(\d+)", line)
    if cpus:
        data["cpus"] = [{"load": int(c[0]), "freq": int(c[1])} for c in cpus]
        data["cpu_avg"] = sum(int(c[0]) for c in cpus) // len(cpus)

    gpu = re.search(r"GR3D_FREQ (\d+)%@?(\d*)", line)
    if gpu:
        data["gpu_load"] = int(gpu.group(1))
        data["gpu_freq"] = int(gpu.group(2)) if gpu.group(2) else 0

    temps = re.findall(r"(\w+)@([\d.]+)C", line)
    data["temps"] = {t[0]: float(t[1]) for t in temps}
    data["gpu_temp"] = data["temps"].get("GPU", data["temps"].get("thermal", 0))

    emc = re.search(r"EMC_FREQ (\d+)%@(\d+)", line)
    if emc:
        data["emc_pct"] = int(emc.group(1))
        data["emc_freq"] = int(emc.group(2))

    return data


PROC_ROOT = "/host/proc" if os.path.isdir("/host/proc") else "/proc"


def _read_proc(pid, name):
    try:
        with open(os.path.join(PROC_ROOT, str(pid), name)) as f:
            return f.read()
    except Exception:
        return ""


def get_ai_processes():
    try:
        page_kb = os.sysconf("SC_PAGE_SIZE") / 1024
    except Exception:
        page_kb = 4

    try:
        mem_total = 1
        for line in open(os.path.join(PROC_ROOT, "meminfo")):
            if line.startswith("MemTotal:"):
                mem_total = int(line.split()[1])
                break
    except Exception:
        mem_total = 4000000

    try:
        pids = [d for d in os.listdir(PROC_ROOT) if d.isdigit()]
    except Exception:
        return []

    procs = []
    for pid in pids:
        cmdline = _read_proc(pid, "cmdline").replace("\x00", " ").strip()
        if not cmdline:
            continue

        is_llama = any(
            k in cmdline for k in ("llama-cpp", "llama-server", "main -m", "main --model")
        )
        is_python = "python3" in cmdline and any(
            k in cmdline for k in ("torch", "tensorrt", "trt", "inference", "model", "fraud")
        )

        if not (is_llama or is_python):
            continue

        stat = _read_proc(pid, "stat")
        statm = _read_proc(pid, "statm")

        cpu_pct = 0.0
        try:
            fields = stat.split()
            utime = int(fields[13])
            stime = int(fields[14])
            starttime = int(fields[21])
            uptime_s = float(open(os.path.join(PROC_ROOT, "uptime")).read().split()[0])
            hz = os.sysconf("SC_CLK_TCK")
            elapsed = uptime_s - (starttime / hz)
            if elapsed > 0:
                cpu_pct = round(100.0 * (utime + stime) / hz / elapsed, 1)
        except Exception:
            pass

        rss_kb = 0
        mem_pct = 0.0
        try:
            rss_pages = int(statm.split()[1])
            rss_kb = rss_pages * page_kb
            mem_pct = round(100.0 * rss_kb / mem_total, 1)
        except Exception:
            pass

        model = "unknown"
        ptype = "python"
        if is_llama:
            m = re.search(r"-m\s+(\S+)", cmdline)
            model = os.path.basename(m.group(1)) if m else "llama"
            ptype = "llama.cpp"
        else:
            if "fraud" in cmdline:
                model = "fraud_detector"
            ptype = "PyTorch/TRT"

        procs.append({
            "pid": pid,
            "cpu": str(cpu_pct),
            "mem": str(mem_pct),
            "rss_mb": round(rss_kb / 1024, 1),
            "model": model,
            "type": ptype,
            "cmd": cmdline[:140],
        })
    return procs


def get_disk():
    try:
        out = subprocess.run(
            ["df", "-h", "/mnt/data"], capture_output=True, text=True, timeout=5
        ).stdout.strip().splitlines()
        if len(out) >= 2:
            p = out[1].split()
            return {"total": p[1], "used": p[2], "avail": p[3], "pct": int(p[4].rstrip("%"))}
    except Exception:
        pass
    return {"total": "?", "used": "?", "avail": "?", "pct": 0}


def get_models():
    models = []
    model_dir = "/mnt/data/models"
    try:
        for f in sorted(os.listdir(model_dir)):
            if f.endswith((".gguf", ".engine", ".onnx")):
                sz = os.path.getsize(os.path.join(model_dir, f))
                models.append({"name": f, "size_mb": round(sz / 1024 / 1024, 1)})
    except Exception:
        pass
    return models


async def tegrastats_reader():
    global tegra_data
    proc = await asyncio.create_subprocess_exec(
        "tegrastats", "--interval", "1000",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    while True:
        line = await proc.stdout.readline()
        if not line:
            break
        tegra_data = parse_tegrastats(line.decode().strip())
        history.append(tegra_data)


@app.on_event("startup")
async def startup():
    asyncio.create_task(tegrastats_reader())


@app.get("/", response_class=HTMLResponse)
async def index():
    with open("/app/templates/index.html") as f:
        return HTMLResponse(f.read())


@app.get("/api/stream")
async def stream():
    async def gen():
        while True:
            d = dict(tegra_data) if tegra_data else {}
            d["processes"] = get_ai_processes()
            d["disk"] = get_disk()
            d["models"] = get_models()
            try:
                d["uptime"] = float(open("/host/proc/uptime").read().split()[0])
            except Exception:
                d["uptime"] = 0
            yield f"data: {json.dumps(d)}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/api/history")
async def get_history():
    return list(history)
