# Jetson Nano AI Lab

Turn a Jetson Nano 4GB into an AI model testing lab with real-time monitoring, containerized workloads, and secure external access.

## Hardware

```
+-------------------------------------------+
|  NVIDIA Jetson Nano 4GB (B01)             |
|                                           |
|  GPU: 128 CUDA cores — Maxwell 5.3        |
|  CPU: 4x ARM Cortex-A57 @ 1.43 GHz       |
|  RAM: 4 GB LPDDR4 (shared CPU/GPU)        |
|  Storage: 64 GB microSD (OS)              |
|            + 1 TB USB 3.0 HDD (data)      |
|  Network: Ethernet + TP-Link USB WiFi     |
|  Power: 5V/4A Barrel Jack (MAXN mode)     |
+-------------------------------------------+
```

| Component | Details |
|---|---|
| **Module** | NVIDIA Jetson Nano 4GB — P3448-0000 Rev B01 |
| **Power** | 5V/4A Barrel Jack, MAXN performance mode |
| **MicroSD** | 64 GB — OS + JetPack |
| **External HDD** | Toshiba USB 3.0 — 1 TB ext4, mounted at `/mnt/data` |
| **Network** | Ethernet (primary), TP-Link USB WiFi (backup) |
| **Host machine** | MacBook Apple Silicon — used for cross-building arm64 container images |

## Software Stack

| Component | Version |
|---|---|
| JetPack | 4.6.1 (last supported for Jetson Nano) |
| Ubuntu | 18.04 (L4T R32.7.1) |
| CUDA | 10.2 |
| TensorRT | 8.2.1 |
| PyTorch | 1.10.0 |
| torchvision | 0.11.1 |
| llama.cpp | build 1273 (CUDA backend) |
| Docker | with NVIDIA runtime |
| Dashboard | FastAPI 0.104 + uvicorn |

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
  |  llama.cpp (native, CUDA)               |
  |  PyTorch + TensorRT (native)            |
  |                                         |
  |  /mnt/data (1 TB HDD)                  |
  |    /models/*.gguf, *.engine, *.onnx     |
  +-----------------------------------------+
```

---

## Step-by-Step Setup

### 1. Flash JetPack

Download JetPack 4.6.1 SD card image (B01) from NVIDIA (6.3 GB compressed, 13.2 GB uncompressed).

```bash
# Format the microSD
diskutil eraseDisk FAT32 JETSON MBRFormat /dev/diskN

# Flash
diskutil unmountDisk /dev/diskN
sudo dd bs=1m if=sd-blob-b01.img of=/dev/rdiskN status=progress
```

### 2. First Boot

Connect HDMI + USB keyboard for the OEM setup wizard:
- Language: French
- Keyboard: French (AZERTY)
- Timezone: Europe/Paris
- Nvpmodel: **MAXN** (full performance, requires barrel jack power)
- Create your user account
- Accept NVIDIA license

After first boot, the system runs Ubuntu 18.04 with L4T R32.7.1, CUDA 10.2, and TensorRT 8.2.1 pre-installed.

If the root partition doesn't auto-resize (microSD shows only ~14 GB instead of 64 GB), fix from the Mac by removing the SD card:
```bash
# Install ext4 tools on Mac (if not installed)
brew install e2fsprogs

# Check and resize
sudo /opt/homebrew/opt/e2fsprogs/sbin/e2fsck -fy /dev/diskNs1
sudo /opt/homebrew/opt/e2fsprogs/sbin/resize2fs /dev/diskNs1
```

### 3. Network — Find the Jetson on the LAN

Plug in Ethernet. The Jetson gets an IP via DHCP. Find it from the Mac:
```bash
# Scan the local network for SSH
nmap -p 22 192.168.x.0/24
```

Or check your router's DHCP leases for `jetson-desktop`.

### 4. SSH Setup

From the Mac, generate an ed25519 key and copy it to the Jetson:
```bash
ssh-keygen -t ed25519
ssh-copy-id user@<jetson-ip>
```

Verify you can connect without password:
```bash
ssh user@<jetson-ip>
```

Then disable password authentication on the Jetson:
```bash
sudo sed -i 's/#PasswordAuthentication yes/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo sed -i 's/PasswordAuthentication yes/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo systemctl restart sshd
```

Optionally, configure NOPASSWD sudo to avoid typing password on every sudo command:
```bash
echo '<user> ALL=(ALL) NOPASSWD:ALL' | sudo tee /etc/sudoers.d/<user>
```

### 5. System Updates

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-pip git wget htop
```

Add `~/.local/bin` to PATH in `~/.bashrc`:
```bash
echo 'export PATH=$HOME/.local/bin:$PATH' >> ~/.bashrc
source ~/.bashrc
```

### 6. Security

```bash
# Firewall — deny all incoming, allow SSH only
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp
sudo ufw --force enable

# Disable IPv6 in UFW (not needed for LAN)
sudo sed -i 's/IPV6=yes/IPV6=no/' /etc/default/ufw
sudo ufw reload

# Brute-force protection
sudo apt install -y fail2ban
sudo systemctl enable fail2ban
sudo systemctl start fail2ban
```

Default fail2ban config: 3 failed attempts = 1 hour ban.

### 7. External Storage

The 64 GB microSD is too small for AI models. Format and mount a USB HDD:

```bash
# Identify the disk
lsblk

# Format as ext4
sudo mkfs.ext4 -L JETSON-DATA /dev/sda1

# Create mount point and mount
sudo mkdir -p /mnt/data
sudo mount /dev/sda1 /mnt/data
sudo chown $USER:$USER /mnt/data

# Auto-mount on boot (nofail = boot even if HDD is disconnected)
echo '/dev/sda1 /mnt/data ext4 defaults,nofail 0 2' | sudo tee -a /etc/fstab

# Create models directory
mkdir -p /mnt/data/models
```

### 8. CUDA Environment

CUDA 10.2 is pre-installed by JetPack but not in PATH by default. Add to `~/.bashrc`:
```bash
echo 'export PATH=/usr/local/cuda-10.2/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda-10.2/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc
```

Add your user to the `video` group (required for GPU access outside of X11):
```bash
sudo usermod -aG video $USER
# Log out and back in for it to take effect
```

Verify everything works:
```bash
nvcc --version          # Should show CUDA 10.2
python3 -c "import tensorrt; print(tensorrt.__version__)"  # 8.2.1.8
```

### 9. Docker + NVIDIA Runtime

Docker is pre-installed with JetPack. Verify the NVIDIA runtime is available:
```bash
sudo docker info | grep -i runtime
# Should list: nvidia
```

Test GPU access inside a container:
```bash
sudo docker run --rm --runtime nvidia nvcr.io/nvidia/l4t-base:r32.7.1 nvidia-smi
```

---

## AI Framework Installation

All frameworks installed natively on the Jetson.

### TensorRT 8.2.1

Included in JetPack 4.6.1, no extra installation needed.

```python
import tensorrt as trt
print(trt.__version__)  # 8.2.1.8
```

### PyTorch 1.10.0

Installed from NVIDIA's Jetson-specific wheel (not PyPI — standard wheels don't support Tegra):

```bash
wget https://nvidia.box.com/shared/static/fjtbno0vpo676a25cgvuqc1wty0fkkg6.whl \
  -O torch-1.10.0-cp36-cp36m-linux_aarch64.whl
pip3 install torch-1.10.0-cp36-cp36m-linux_aarch64.whl
```

> **Important:** numpy must be compiled from source — pip wheels use newer ARM NEON instructions (vld1q_*_x4) incompatible with Cortex-A57:
> ```bash
> pip3 install --no-binary numpy numpy==1.19.5
> ```
> This takes ~10 minutes to compile.

### torchvision 0.11.1

Built from source to match PyTorch 1.10:

```bash
sudo apt install -y libjpeg-dev libpng-dev
git clone --branch v0.11.1 https://github.com/pytorch/vision.git
cd vision && python3 setup.py install
```

### llama.cpp with CUDA

CUDA 10.2 doesn't support C++17, so the latest llama.cpp won't build. Use commit `99115f3` (build 1273):

```bash
git clone https://github.com/ggerganov/llama.cpp.git
cd llama.cpp
git checkout 99115f3
```

Install GCC 8 (GCC 7 lacks required NEON intrinsics, CUDA 10.2 max is GCC 8):
```bash
sudo apt install -y gcc-8 g++-8
```

Apply two patches before building:

**Patch 1** — NEON `vld1q_*_x4` intrinsics (missing in GCC 8, needs GCC 9+):
Add fallback inline functions in `k_quants.c` for `vld1q_s8_x4`, `vld1q_u8_x4`, `vld1q_f32_x4`.

**Patch 2** — CUBLAS TF32 guard (undefined in CUDA 10.2):
```c
#ifndef CUBLAS_TF32_TENSOR_OP_MATH
#define CUBLAS_TF32_TENSOR_OP_MATH CUBLAS_TENSOR_OP_MATH
#endif
```

Build:
```bash
make LLAMA_CUBLAS=1 \
  CUDA_DOCKER_ARCH=sm_53 \
  CC=gcc-8 CXX=g++-8 \
  NVCCFLAGS="-arch=sm_53" \
  -j4

sudo cp main /usr/local/bin/llama-cpp
```

Test:
```bash
llama-cpp -m /mnt/data/models/tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf \
  -p "What is machine learning?" -n 128 --n-gpu-layers 99
# ~4.3 tok/s generation, ~3.8 tok/s prompt processing
```

---

## Dashboard

A real-time monitoring interface accessible from any browser.

### Features

- GPU load gauge with frequency and temperature
- Per-core CPU usage bars (4x Cortex-A57)
- RAM and swap usage with gauge
- Disk usage for `/mnt/data`
- Real-time 60-second chart (GPU / CPU / RAM)
- AI process table — detects running AI workloads across all containers
- Models on disk listing (`.gguf`, `.engine`, `.onnx`)

### How it works

- The backend runs `tegrastats` to parse GPU/CPU/RAM/temperature metrics every second
- Process detection reads `/host/proc` (host procfs mounted read-only) to find AI processes across all containers — matches keywords like `tensorrt`, `torch`, `llama`, `fraud`, `inference`
- Data is streamed to the frontend via Server-Sent Events (SSE)
- The frontend uses Chart.js for real-time graphs and SVG gauges for load indicators
- Auto-reconnects if the connection drops

### Container

```bash
docker run -d --name jetson-dashboard \
  --restart unless-stopped \
  -p 8080:8080 \
  -v /proc:/host/proc:ro \
  -v /mnt/data/models:/mnt/data/models:ro \
  --pid=host \
  quay.io/mouachan/jetson-dashboard:latest
```

`--pid=host` and the `/proc` mount are required so the dashboard can see processes running on the host and in other containers.

---

## AI Models

### Fraud Detection (TensorRT FP16)

A transaction fraud detection model running continuous inference in a dedicated container.

| | |
|---|---|
| **Engine** | ONNX converted to TensorRT FP16 on the Jetson |
| **Input** | 30 features per transaction (amount, time, v1-v28) |
| **Batch size** | 32 transactions |
| **Output** | Fraud probability [0-1], threshold at 0.5 |
| **Performance** | ~310 tx/s |
| **Runtime** | Pure TensorRT + pycuda (no PyTorch dependency) |

Convert ONNX to TensorRT engine (run on the Jetson):
```bash
/usr/src/tensorrt/bin/trtexec \
  --onnx=/mnt/data/models/fraud_detector.onnx \
  --saveEngine=/mnt/data/models/fraud_detector.engine \
  --fp16
```

Run:
```bash
docker run -d --name fraud-detector \
  --restart unless-stopped \
  --runtime nvidia \
  -v /mnt/data/models:/models:ro \
  quay.io/mouachan/jetson-fraud-detector:latest
```

### llama.cpp (LLM Inference)

Installed natively (see [AI Framework Installation](#ai-framework-installation) above).

| | |
|---|---|
| **Model** | TinyLlama 1.1B Q4_K_M (637.8 MB) |
| **Performance** | ~4.3 tok/s generation |
| **GPU offload** | Full (`--n-gpu-layers 99`) |

---

## External Access — Cloudflare Tunnel

Secure external access without opening any port on the router.

Install `cloudflared` on the Jetson:
```bash
wget https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64.deb
sudo dpkg -i cloudflared-linux-arm64.deb
```

Authenticate and create tunnel:
```bash
cloudflared login
cloudflared tunnel create jetson-lab
```

Configure `/etc/cloudflared/config.yml`:
```yaml
tunnel: <tunnel-id>
credentials-file: /home/<user>/.cloudflared/<tunnel-id>.json

ingress:
  - hostname: jetson.yourdomain.com
    service: http://localhost:8080
  - service: http_status:404
```

Create DNS record and run as service:
```bash
cloudflared tunnel route dns jetson-lab jetson.yourdomain.com
sudo cloudflared service install
sudo systemctl enable cloudflared
sudo systemctl start cloudflared
```

Point your domain's nameservers to Cloudflare (replace existing NS records).

---

## Building & Deploying Containers

Images are cross-built on Mac with podman (arm64) and pushed to Quay.io. Docker on the Jetson pulls and runs them.

### Build (Mac)

```bash
# Dashboard
cd dashboard
podman build --platform linux/arm64 -t quay.io/mouachan/jetson-dashboard:latest .
podman push quay.io/mouachan/jetson-dashboard:latest

# Fraud detector
cd ../fraud-model
podman build --platform linux/arm64 -t quay.io/mouachan/jetson-fraud-detector:latest .
podman push quay.io/mouachan/jetson-fraud-detector:latest
```

### Deploy (Jetson)

Use the service manager script:

```bash
scp dashboard/jetson-services.sh user@<jetson-ip>:~/
```

| Command | Action |
|---|---|
| `./jetson-services.sh start` | Start dashboard + fraud detector |
| `./jetson-services.sh stop` | Stop all services |
| `./jetson-services.sh restart` | Restart all services |
| `./jetson-services.sh status` | Show container status + GPU + RAM |
| `./jetson-services.sh update` | Pull latest images + restart |
| `./jetson-services.sh logs [name]` | Tail container logs |

---

## Network & Security

| Layer | Method |
|---|---|
| Authentication | SSH key-only (password auth disabled) |
| Brute-force protection | fail2ban (3 attempts, 1h ban) |
| Firewall | UFW — SSH port 22 only |
| External access | Cloudflare Tunnel (no port forwarding, no open ports) |

---

## Project Structure

```
.
├── README.md
├── dashboard/
│   ├── Containerfile           # Dashboard container (python:3.8-slim)
│   ├── requirements.txt        # FastAPI + uvicorn
│   ├── jetson-services.sh      # Service manager script for Jetson
│   ├── app/
│   │   └── main.py             # Backend — tegrastats + /proc parsing + SSE
│   ├── templates/
│   │   └── index.html          # Frontend — dark theme, gauges, charts
│   └── static/
├── fraud-model/
│   ├── Containerfile           # Fraud detector container (l4t-base r32.7.1)
│   └── fraud_tensorrt.py       # TensorRT FP16 inference loop
```

## Known Limitations

- **RAM**: 4 GB shared CPU/GPU — max model size ~1-2B parameters (quantized)
- **GPU**: 128 CUDA cores, Maxwell arch, compute capability 5.3
- **CUDA 10.2**: Max GCC 8 as host compiler, no C++17 support
- **Storage**: HDD (not SSD) — slow model loading, normal inference speed once loaded
- **vLLM**: Not supported (requires compute capability >= 7.0)
