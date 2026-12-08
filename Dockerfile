# syntax=docker/dockerfile:1.7
# Shared runtime for all production video pipelines.
FROM python:3.11-slim-bookworm

ARG DEBIAN_FRONTEND=noninteractive

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TORCH_HOME=/opt/model-cache/torch \
    HF_HOME=/opt/model-cache/huggingface \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    COPILOT_AUTO_UPDATE=false \
    PUPPETEER_SKIP_DOWNLOAD=true

LABEL org.opencontainers.image.source="https://github.com/mohjj0206/daily-crypto-podcast" \
      org.opencontainers.image.description="幣看深潛 shared production runtime"

# Include the tools used by the existing workflows (git commits, gh releases,
# encrypted media-library handling, FFmpeg and Traditional Chinese typography).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && mkdir -p -m 755 /etc/apt/keyrings \
    && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
       -o /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
       > /etc/apt/sources.list.d/github-cli.list \
    && curl -fsSL https://deb.nodesource.com/setup_22.x -o /tmp/nodesource_setup.sh \
    && bash /tmp/nodesource_setup.sh \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
       bash ca-certificates curl ffmpeg fonts-noto-cjk git gh openssl nodejs \
       build-essential nscd pkg-config tesseract-ocr tesseract-ocr-chi-tra tesseract-ocr-eng \
    && npm install --global @github/copilot \
    # Revideo's vite-plugin resolves mp4-wasm from its own package ancestry.
    # Install it as a direct global dependency alongside the Revideo packages,
    # because this container intentionally uses a global, non-project npm setup.
    && npm install --global --no-audit --no-fund mp4-wasm@1.0.6 @revideo/core@0.11.0 @revideo/2d@0.11.0 @revideo/telemetry@0.11.0 @revideo/ffmpeg@0.11.0 @revideo/renderer@0.11.0 @revideo/ui@0.11.0 @revideo/vite-plugin@0.11.0 vite@8.1.2 typescript@6.0.3 \
    && node --version \
    && copilot --version \
    && rm -f /tmp/nodesource_setup.sh \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/podcast

COPY requirements.txt /tmp/requirements.txt
COPY requirements-notebooklm.txt /tmp/requirements-notebooklm.txt

# Keep the same CPU-only ML stack and package versions used by the current
# production workflows. The image is immutable once published under a SHA tag.
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r /tmp/requirements.txt \
    && python -m pip install --no-cache-dir -r /tmp/requirements-notebooklm.txt \
    && python -m pip install --no-cache-dir \
       torch==2.5.1 torchvision==0.20.1 \
       --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install --no-cache-dir \
       open_clip_torch==2.32.0 faster-whisper==1.1.1 \
    && python -m playwright install-deps chromium \
    && python -m playwright install chromium \
    && mkdir -p "$TORCH_HOME" "$HF_HOME" "$PLAYWRIGHT_BROWSERS_PATH" \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
