# Jetson Nano AI Lab

Turn a Jetson Nano 4GB into an AI model testing lab with real-time monitoring.

## What's inside

- **Real-time Dashboard** — GPU, CPU, RAM, temperatures, AI processes (FastAPI + SSE + Chart.js)
- **Fraud Detection Model** — TensorRT FP16 inference engine (~310 tx/s)
- **llama.cpp** — LLM inference with CUDA backend (~4.3 tok/s)
- **Cloudflare Tunnel** — Secure external access, no port forwarding

## Architecture

```
                    Internet
                       |
              Cloudflare Tunnel
                       |
            jetson.ouachani.org
                       |
  +--------------------+--------------------+
  |           Jetson Nano 4GB               |
  |                                         |
  |  +------------------+  +-----------+    |
  |  | jetson-dashboard |  | fraud-    |    |
  |  | FastAPI + SSE    |  | detector  |    |
  |  | port 8080        |  | TensorRT  |    |
  |  +--------+---------+  | FP16      |    |
  |           |             +-----------+    |
  |     tegrastats + /proc                  |
  |                                         |
  |  GPU: 128 CUDA cores (Maxwell 5.3)      |
  |  CPU: 4x Cortex-A57                     |
  |  RAM: 4 GB shared                       |
  +-----------------------------------------+
```

## Dashboard

A real-time monitoring interface accessible from any browser.

**Features:**
- GPU load gauge with frequency and temperature
- Per-core CPU usage bars
- RAM and swap usage with gauge
- Disk usage for `/mnt/data`
- Real-time 60-second chart (GPU / CPU / RAM)
- AI process table — automatically detects running AI workloads across all containers
- Models on disk listing (`.gguf`, `.engine`, `.onnx`)

**How it works:**
- The backend runs `tegrastats` to parse GPU/CPU/RAM/temperature metrics every second
- Process detection reads `/host/proc` (host procfs mounted read-only) to find AI processes across containers — matches keywords like `tensorrt`, `torch`, `llama`, `fraud`, `inference`
- Data is streamed to the frontend via Server-Sent Events (SSE)
- The frontend uses Chart.js for real-time graphs and SVG gauges for load indicators
- Auto-reconnects if the connection drops

**Container setup:**
```bash
docker run -d --name jetson-dashboard \
  -p 8080:8080 \
  -v /proc:/host/proc:ro \
  -v /mnt/data/models:/mnt/data/models:ro \
  --pid=host \
  quay.io/mouachan/jetson-dashboard:latest
```

The `--pid=host` and `/proc` mount are required so the dashboard can see processes running on the host and in other containers.

## AI Models

### Fraud Detection (TensorRT FP16)

A transaction fraud detection model running continuous inference in a dedicated container.

- **Engine**: ONNX model converted to TensorRT FP16 on the Jetson (`trtexec --onnx=model.onnx --saveEngine=model.engine --fp16`)
- **Input**: 30 features per transaction (amount, time, v1-v28)
- **Batch size**: 32 transactions
- **Output**: Fraud probability [0-1], threshold at 0.5
- **Performance**: ~310 tx/s on Jetson Nano
- **Runtime**: Pure TensorRT + pycuda (no PyTorch dependency)

```bash
docker run -d --name fraud-detector \
  --runtime nvidia \
  -v /mnt/data/models:/models:ro \
  quay.io/mouachan/jetson-fraud-detector:latest
```

### llama.cpp (LLM Inference)

Generative AI with CUDA-accelerated inference, installed natively on the Jetson.

- **Binary**: `/usr/local/bin/llama-cpp`
- **Build**: Commit 99115f3 (build 1273) — last version compatible with CUDA 10.2
- **Patches applied**: NEON `vld1q_*_x4` intrinsics fallback for GCC 8, `CUBLAS_TF32_TENSOR_OP_MATH` guard
- **Test model**: TinyLlama 1.1B Q4_K_M (637.8 MB)
- **Performance**: ~4.3 tok/s generation, ~3.8 tok/s prompt processing

```bash
llama-cpp -m /mnt/data/models/tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf \
  -p "What is machine learning?" -n 128 --n-gpu-layers 99
```

## AI Framework Installation

All frameworks are installed **natively** on the Jetson (not in containers).

### TensorRT 8.2.1
Included in JetPack 4.6.1, no extra installation needed.

```python
import tensorrt as trt
print(trt.__version__)  # 8.2.1.8
```

### PyTorch 1.10.0
Installed from NVIDIA's Jetson-specific wheel:

```bash
pip3 install torch-1.10.0-cp36-cp36m-linux_aarch64.whl
```

> numpy must be compiled from source (`pip3 install --no-binary numpy numpy==1.19.5`) — pip wheels use newer ARM instructions incompatible with Cortex-A57.

### torchvision 0.11.1
Built from source to match PyTorch 1.10:

```bash
git clone --branch v0.11.1 https://github.com/pytorch/vision.git
cd vision && python3 setup.py install
```

### llama.cpp (CUDA)
See above. Requires GCC 8 and specific patches for CUDA 10.2 compatibility.

## Quick Start

### Build images (from Mac with podman)

```bash
# Dashboard
cd dashboard
podman build --platform linux/arm64 -t quay.io/mouachan/jetson-dashboard:latest .

# Fraud detector
cd fraud-model
podman build --platform linux/arm64 -t quay.io/mouachan/jetson-fraud-detector:latest .

# Push
podman push quay.io/mouachan/jetson-dashboard:latest
podman push quay.io/mouachan/jetson-fraud-detector:latest
```

### Deploy on Jetson

```bash
# Copy the service manager
scp dashboard/jetson-services.sh <user>@<jetson-ip>:~/

# Start everything
./jetson-services.sh start

# Other commands
./jetson-services.sh status    # Show container status + GPU + RAM
./jetson-services.sh stop      # Stop all services
./jetson-services.sh update    # Pull latest images + restart
./jetson-services.sh logs      # Tail dashboard logs
```

## Stack

| Component | Version |
|---|---|
| JetPack | 4.6.1 (L4T R32.7.1, Ubuntu 18.04) |
| CUDA | 10.2 |
| TensorRT | 8.2.1 |
| PyTorch | 1.10.0 (NVIDIA Jetson wheel) |
| llama.cpp | build 1273 (CUDA backend) |
| Dashboard | FastAPI 0.104 + uvicorn |

## Project Structure

```
.
├── SETUP.md                    # Detailed setup log
├── dashboard/
│   ├── Containerfile           # Dashboard container (python:3.8-slim)
│   ├── requirements.txt        # FastAPI + uvicorn
│   ├── jetson-services.sh      # Service manager script
│   ├── app/
│   │   └── main.py             # Backend (tegrastats + /proc parsing + SSE)
│   ├── templates/
│   │   └── index.html          # Frontend (dark theme, gauges, charts)
│   ├── static/
│   └── fraud-model/
│       ├── Containerfile       # Fraud detector container (l4t-base)
│       └── fraud_tensorrt.py   # TensorRT FP16 inference loop
```

## Known Limitations

- **RAM**: 4 GB shared CPU/GPU — max model size ~1-2B parameters (quantized)
- **GPU**: 128 CUDA cores, Maxwell arch, compute capability 5.3
- **CUDA 10.2**: Max GCC 8 as host compiler, no C++17 support
- **vLLM**: Not supported (requires compute capability >= 7.0)
