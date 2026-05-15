# Jetson Nano 4GB AI Lab Setup

## Hardware Inventory

| Component | Details |
|---|---|
| **Module** | NVIDIA Jetson Nano 4GB — P3448-0000 Rev B01 |
| **Serial marking** | R-R-NVA-P3448 |
| **Power supply** | 5V/4A Barrel Jack |
| **MicroSD** | 64 GB (FAT32, labeled JETSON) |
| **HDD 1** | Toshiba External USB 3.0 — 1 TB (HDD, currently HFS+) |
| **HDD 2** | Maxtor HX-M101TCB/GMR — 1 TB (HDD, NTFS, read-only on Mac) |
| **WiFi** | TP-Link USB WiFi dongle |
| **Network** | Ethernet (primary), WiFi (backup) |
| **Host machine** | MacBook (Apple Silicon, USB-C) with Wavlink USB dock |

## Software Stack (Target)

| Component | Version |
|---|---|
| **JetPack** | 4.6.1 (last supported for Jetson Nano) |
| **Ubuntu** | 18.04 (L4T R32.7.1) |
| **CUDA** | 10.2 |
| **TensorRT** | Included in JetPack 4.6.1 |
| **AI Runtime** | llama.cpp (generative), TensorRT (predictive) |

> **Note:** vLLM is not compatible with Jetson Nano (requires compute capability >= 7.0, Nano is 5.3 Maxwell).

## Setup Log

### 1. Disk Preparation (Mac side)

#### Recovery Backup
Backed up the `recovery/` folder from Toshiba HDD to Mac before reformatting:
```bash
mkdir -p ~/projects/jetson-nano/4GB/recovery-backup
rsync -av \
  --exclude='node_modules' --exclude='.git' --exclude='__pycache__' \
  --exclude='build' --exclude='dist' --exclude='.cache' --exclude='.tox' \
  --exclude='venv' --exclude='.venv' --exclude='.DS_Store' \
  /Volumes/TOSHIBA/recovery/ ~/projects/jetson-nano/4GB/recovery-backup/
```
Result: 26 GB backed up (excluding unnecessary build artifacts).

#### MicroSD Formatting
The 64 GB microSD had a corrupted filesystem (FAT with 0 bytes, unmountable). Reformatted:
```bash
diskutil eraseDisk FAT32 JETSON MBRFormat disk6
```

### 2. JetPack Installation

#### Download
Downloaded JetPack 4.6.1 SD card image (B01) from NVIDIA:
```bash
curl -L -o /tmp/jetson-nano-jp461.zip "https://developer.nvidia.com/jetson-nano-sd-card-image"
```
File: 6.3 GB compressed, 13.2 GB uncompressed (`sd-blob-b01.img`).

#### Flash MicroSD
```bash
diskutil unmountDisk disk6
sudo dd bs=1m if=/tmp/sd-blob-b01.img of=/dev/rdisk6 status=progress
```

### 3. First Boot

Completed via HDMI + USB keyboard. OEM wizard configured:
- Language: French
- Keyboard: French (AZERTY)
- User: mourad
- Nvpmodel: MAXN

Partition resize required manual fix from Mac:
```bash
sudo /opt/homebrew/opt/e2fsprogs/sbin/e2fsck -fy /dev/disk4s1
sudo /opt/homebrew/opt/e2fsprogs/sbin/resize2fs /dev/disk4s1
```

**Note:** MicroSD slot push-push mechanism is broken. Card held in place by case pressure.

### 4. SSH Configuration (DONE)

- **IP**: Assigned via DHCP (use `nmap -p 22 192.168.x.0/24` to discover)
- **Hostname**: jetson-desktop
- **SSH keys**: ed25519 keys configured
- **Password auth**: disabled (key-only)

### 5. Security (DONE)

- **UFW**: active, port 22 only, IPv6 disabled
- **Fail2ban**: active, 3 attempts max, 1h ban
- **Password authentication**: disabled in sshd_config

### 6. Storage (DONE)

Toshiba HDD reformatted and mounted:
```bash
sudo mkfs.ext4 -L JETSON-DATA /dev/sda1
sudo mount /dev/sda1 /mnt/data
```
- **Mount point**: /mnt/data
- **Capacity**: 916 GB (870 GB free)
- **Auto-mount**: configured in /etc/fstab with nofail option

### 7. AI Frameworks (DONE)

| Framework | Version | Notes |
|---|---|---|
| **TensorRT** | 8.2.1 | Included in JetPack, FP16 inference verified |
| **PyTorch** | 1.10.0 | NVIDIA Jetson wheel, CUDA working on Tegra X1 |
| **torchvision** | 0.11.1 | Built from source (matching PyTorch 1.10) |
| **llama.cpp** | build 1273 | Commit 99115f3, CUDA backend, ~4.3 tok/s generation |

> **Build notes:** CUDA 10.2 limits GCC to version 8 and doesn't support C++17. llama.cpp required patching NEON intrinsics (`vld1q_*_x4` fallback) and a `CUBLAS_TF32_TENSOR_OP_MATH` guard for older CUBLAS.

### 8. AI Dashboard (DONE)

Real-time monitoring dashboard built with FastAPI + SSE, containerized and deployed via Docker.

- **Frontend**: Dark theme, gauge animations, Chart.js real-time graphs (GPU/CPU/RAM)
- **Backend**: Parses `tegrastats`, reads `/host/proc` for cross-container process detection
- **Registry**: `quay.io/mouachan/jetson-dashboard:latest`
- **Port**: 8080

### 9. Fraud Detection Model (DONE)

TensorRT FP16 inference engine for transaction fraud detection, running in a separate container.

- **Input**: 30 features (amount, time, v1-v28), batch size 32
- **Output**: Fraud probability [0-1]
- **Performance**: ~310 tx/s on Jetson Nano
- **Registry**: `quay.io/mouachan/jetson-fraud-detector:latest`

### 10. External Access — Cloudflare Tunnel (DONE)

Secure external access without port forwarding via Cloudflare Tunnel.

- **URL**: `https://jetson.ouachani.org`
- **Service**: `cloudflared` running as systemd service
- **Config**: Tunnel routes `jetson.ouachani.org` to `localhost:8080`
- **DNS**: Domain nameservers pointed to Cloudflare

## Network & Security

| Layer | Method | Status |
|---|---|---|
| Authentication | SSH key-only (password auth disabled) | DONE |
| Brute-force protection | fail2ban (3 attempts, 1h ban) | DONE |
| Firewall | UFW — SSH port 22 only | DONE |
| External access | Cloudflare Tunnel (no port forwarding) | DONE |

## Known Limitations

- **RAM**: 4 GB shared CPU/GPU — max model size ~1-2B parameters (quantized)
- **GPU**: 128 CUDA cores, Maxwell arch, compute capability 5.3
- **Storage**: HDD (not SSD) — slow model loading, normal inference speed once loaded
- **vLLM**: Not supported (requires compute capability >= 7.0)
