# syntax=docker/dockerfile:1.7
#
# Maestro image for RunPod (or any Linux host with an NVIDIA GPU).
# Mirrors the Pinokio Linux install for H3 Sol-capable GPUs: Python 3.11,
# PyTorch 2.10 / CUDA 13.0 (needs NVIDIA driver 580+ on the host).
#
# Build from the repository root:
#   docker build -f docker/runpod/Dockerfile -t maestro .
#
# Code and the Python environment live in the image (/opt/maestro, /opt/venv).
# At start, entrypoint.sh syncs the code to /workspace/maestro (RunPod's
# persistent volume) and runs from there, so models, LoRAs, outputs, settings
# and the Hugging Face cache survive pod restarts and image updates.

FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl git git-lfs rsync ffmpeg build-essential \
        libgl1 libglib2.0-0 libsndfile1 libportaudio2 espeak-ng \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

RUN uv venv /opt/venv --python 3.11

WORKDIR /opt/maestro

# Python dependencies first, so code-only changes reuse these layers.
# Same order as install.js + torch.js (Linux, H3 Sol runtime).
COPY app/requirements.txt app/requirements.txt
RUN uv pip install -r app/requirements.txt --index-strategy unsafe-best-match \
    && uv pip install hf-xet pip

# Unlike the Windows wheels, Linux PyTorch loads CUDA from the nvidia-* packages,
# so install it with its dependencies to get the CUDA 13 libraries.
RUN uv pip install torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 \
        --index-url https://download.pytorch.org/whl/cu130 \
        --reinstall-package torch --reinstall-package torchvision --reinstall-package torchaudio \
    && python -c "import torch, torchvision, torchaudio; print('torch', torch.__version__, 'cuda', torch.version.cuda)" \
    && uv pip install xformers==0.0.35 \
        --index-url https://download.pytorch.org/whl/cu130 --reinstall --no-deps \
    && uv pip install "triton>=3.6,<3.7" --reinstall \
    && uv pip install --reinstall --no-deps \
        https://github.com/deepbeepmeep/kernels/releases/download/Light2xv/lightx2v_kernel-0.0.2+torch2.10.0-cp311-abi3-linux_x86_64.whl \
        https://github.com/nunchaku-ai/nunchaku/releases/download/v1.2.1/nunchaku-1.2.1+cu13.0torch2.10-cp311-cp311-linux_x86_64.whl

# Optional accelerators. Each helper is a soft no-op when its wheel does not
# apply (some need a specific GPU, which is absent at build time).
COPY app/scripts app/scripts
RUN cd app \
    && (python scripts/install_optional_cuda_acceleration.py || true) \
    && (python scripts/install_gguf_kernels.py || true) \
    && (python scripts/install_wgp_kernels.py || true) \
    && (python scripts/install_sagegp.py || true) \
    && python -c "import torch, xformers, triton; print('torch', torch.__version__, 'cuda', torch.version.cuda)"

COPY . .

# React UI (it imports shared JSON from app/, so build after the full copy).
RUN cd ui && npm ci && npm run build && rm -rf node_modules

# GPL-3.0 seed-vc component is distributed separately (same pin as install.js).
RUN rm -rf app/postprocessing/seedvc \
    && git clone --depth 1 --branch v1.0.0 https://github.com/Blizaine/maestro-seedvc app/postprocessing/seedvc \
    && rm -rf app/postprocessing/seedvc/.git

COPY docker/runpod/entrypoint.sh /usr/local/bin/maestro-entrypoint
RUN chmod +x /usr/local/bin/maestro-entrypoint

ENV SERVER_NAME=0.0.0.0 \
    SERVER_PORT=7860 \
    MAESTRO_LAUNCHER_SCRIPT=start.js \
    MAESTRO_DATA_DIR=/workspace/maestro \
    HF_HOME=/workspace/hf-cache

EXPOSE 7860

ENTRYPOINT ["/usr/local/bin/maestro-entrypoint"]
