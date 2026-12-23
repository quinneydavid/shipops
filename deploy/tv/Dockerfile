# ShipOps TV: on-demand HLS stream of the War Room, rendered by headless Chromium on an NVIDIA GPU.
#
#   docker build -f deploy/tv/Dockerfile -t shipops-tv:dev .          (from the repo root)
#
# What matters for the GPU (learned on a Tesla P4, driver 580):
# - ffmpeg 7.1.x: ffmpeg 8/9 want a newer NVENC API than driver 580 offers. Debian 13 ships 7.1.x; the build
#   fails if that ever changes.
# - The NVIDIA container runtime mounts the driver's GL/EGL/Vulkan libraries but NOT the ICD files. Without
#   /usr/share/vulkan/icd.d/nvidia_icd.json and /usr/share/glvnd/egl_vendor.d/10_nvidia.json Chromium silently
#   falls back to SwiftShader (~0.7 fps). They are baked in here (deploy/tv/icd).
# - NVIDIA_DRIVER_CAPABILITIES=all (graphics for GL/Vulkan, video for NVENC).
# Runs as a numeric non-root user and works with a read-only root filesystem (writes only to /tmp).
FROM debian:trixie-20261027-slim

ARG PLAYWRIGHT_VERSION=1.58.0
ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright \
    NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=all \
    PATH=/opt/venv/bin:$PATH HOME=/tmp \
    SHIPOPS_TV_WORKDIR=/tmp/shipops-tv SHIPOPS_TV_TUNING_DIR=/opt/shipops-tv/tuning \
    SHIPOPS_TV_HOST=0.0.0.0 SHIPOPS_TV_PORT=8750

# ffmpeg (7.1.x, with h264_nvenc), glvnd EGL/GL + the Vulkan loader for the driver libraries, a font for the
# tuning loop, tini as PID 1 (reaps Chromium's children), PulseAudio as the TV's sound card (the page plays into a
# null sink, ffmpeg records it: music, radio and casters in the stream).
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates python3 python3-venv ffmpeg fonts-dejavu-core \
      libegl1 libgl1 libgles2 libglvnd0 libvulkan1 tini pulseaudio \
 && ffmpeg -hide_banner -version | head -n1 | grep -Eq '^ffmpeg version 7\.1\.' \
 && ffmpeg -hide_banner -encoders | grep -q ' h264_nvenc ' \
 && python3 -m venv /opt/venv \
 && pip install "playwright==${PLAYWRIGHT_VERSION}" \
 && playwright install --with-deps chromium \
 && chmod -R a+rX /opt/ms-playwright \
 && rm -rf /var/lib/apt/lists/* /tmp/* /root/.cache

COPY deploy/tv/icd/nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json
COPY deploy/tv/icd/10_nvidia.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json

COPY pyproject.toml README.md LICENSE /src/
COPY shipops /src/shipops
RUN pip install /src \
 && rm -rf /src \
 && shipops tv tuning --profile standard --out /opt/shipops-tv/tuning \
 && shipops tv tuning --profile native --out /opt/shipops-tv/tuning-native \
 && useradd --uid 10001 --user-group --no-create-home --home-dir /tmp --shell /usr/sbin/nologin tv

USER 10001:10001
EXPOSE 8750
ENTRYPOINT ["/usr/bin/tini", "--", "shipops", "tv"]
CMD ["serve"]
