# Multi-stage Dockerfile for ChatterPi AI Animatronic System
# Supports both NVIDIA Jetson (with CUDA) and Raspberry Pi 5 platforms

# Build arguments for platform selection
ARG PLATFORM=jetson
ARG PYTHON_VERSION=3.11
ARG POETRY_VERSION=1.7.1
ARG CUDA_VERSION=11.8.0

# =============================================================================
# BASE STAGE - Common dependencies for all platforms
# =============================================================================
FROM python:${PYTHON_VERSION}-slim AS base

# Build arguments
ARG PLATFORM
ARG POETRY_VERSION

# Environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    POETRY_VERSION=${POETRY_VERSION} \
    POETRY_HOME="/opt/poetry" \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_NO_INTERACTION=1 \
    PATH="/opt/poetry/bin:$PATH"

# Install system dependencies common to all platforms
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Build essentials
    build-essential \
    gcc \
    g++ \
    cmake \
    pkg-config \
    wget \
    curl \
    git \
    # Python dependencies
    python3-dev \
    python3-pip \
    # OpenCV dependencies
    libopencv-dev \
    python3-opencv \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    libgstreamer1.0-0 \
    libgstreamer-plugins-base1.0-0 \
    # Audio libraries
    libasound2-dev \
    libportaudio2 \
    libportaudiocpp0 \
    portaudio19-dev \
    libsndfile1-dev \
    alsa-utils \
    pulseaudio \
    ffmpeg \
    # I2C tools
    i2c-tools \
    libi2c-dev \
    python3-smbus \
    # USB and camera support
    libusb-1.0-0-dev \
    v4l-utils \
    libv4l-dev \
    # Network utilities
    iputils-ping \
    net-tools \
    # System monitoring
    htop \
    nano \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
RUN curl -sSL https://install.python-poetry.org | python3 -

# Create app user and directories
RUN groupadd -g 1000 chatterpi && \
    useradd -u 1000 -g chatterpi -m -s /bin/bash chatterpi && \
    # Add user to necessary groups for hardware access
    usermod -aG audio,video,i2c,dialout chatterpi || true && \
    # Create app directories
    mkdir -p /app /app/logs /app/data /app/models && \
    chown -R chatterpi:chatterpi /app

WORKDIR /app

# =============================================================================
# JETSON STAGE - NVIDIA Jetson specific dependencies
# =============================================================================
FROM nvcr.io/nvidia/l4t-pytorch:r35.2.1-pth2.0-py3 AS jetson-deps

# Install additional Jetson-specific packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Audio libraries
    libasound2-dev \
    libportaudio2 \
    libportaudiocpp0 \
    portaudio19-dev \
    libsndfile1-dev \
    alsa-utils \
    pulseaudio \
    ffmpeg \
    # I2C tools
    i2c-tools \
    libi2c-dev \
    python3-smbus \
    # USB and camera support
    libusb-1.0-0-dev \
    v4l-utils \
    libv4l-dev \
    # Network utilities
    iputils-ping \
    net-tools \
    curl \
    wget \
    # System monitoring
    htop \
    nano \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry for Jetson
RUN pip3 install --upgrade pip && \
    pip3 install poetry==1.7.1

# Set CUDA environment variables
ENV CUDA_HOME=/usr/local/cuda \
    PATH=/usr/local/cuda/bin:${PATH} \
    LD_LIBRARY_PATH=/usr/local/cuda/lib64:${LD_LIBRARY_PATH} \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,video

# Create app user and directories for Jetson
RUN groupadd -g 1000 chatterpi || true && \
    useradd -u 1000 -g chatterpi -m -s /bin/bash chatterpi || true && \
    usermod -aG audio,video,i2c,dialout,gpio chatterpi || true && \
    mkdir -p /app /app/logs /app/data /app/models && \
    chown -R chatterpi:chatterpi /app

WORKDIR /app

# =============================================================================
# RASPBERRY PI STAGE - Raspberry Pi specific dependencies
# =============================================================================
FROM base AS raspberry-deps

# Install Raspberry Pi specific packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    # GPIO libraries
    python3-rpi.gpio \
    raspi-gpio \
    wiringpi \
    # Hardware acceleration
    libraspberrypi0 || true \
    && rm -rf /var/lib/apt/lists/*

# =============================================================================
# BUILDER STAGE - Install Python dependencies
# =============================================================================
FROM ${PLATFORM}-deps AS builder

ARG PLATFORM

# Copy dependency files
COPY --chown=chatterpi:chatterpi pyproject.toml poetry.lock* /app/

# Switch to app user for Raspberry Pi
USER chatterpi

# Configure Poetry
RUN poetry config virtualenvs.create false || true

# Install dependencies based on platform
RUN if [ "$PLATFORM" = "jetson" ]; then \
        poetry install --no-root --only main --extras jetson || pip3 install -r requirements.txt; \
    elif [ "$PLATFORM" = "raspberry" ]; then \
        poetry install --no-root --only main --extras raspberry || pip3 install -r requirements.txt; \
    else \
        poetry install --no-root --only main || pip3 install -r requirements.txt; \
    fi

# =============================================================================
# DEVELOPMENT STAGE - Additional development tools
# =============================================================================
FROM builder AS development

USER root

# Install development tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Development utilities
    vim \
    tmux \
    gdb \
    strace \
    # Python development
    ipython3 \
    python3-pytest \
    python3-coverage \
    # Network debugging
    tcpdump \
    netcat-openbsd \
    # Performance monitoring
    sysstat \
    iotop \
    && rm -rf /var/lib/apt/lists/*

USER chatterpi

# Install development dependencies
RUN poetry install --no-root --with dev || pip3 install pytest pytest-asyncio pytest-cov

# Copy application code
COPY --chown=chatterpi:chatterpi . /app

# Download YOLO model during build
RUN python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')" || echo "YOLO model download skipped"

# Development environment variables
ENV PYTHONDONTWRITEBYTECODE=0 \
    DEBUG=true \
    LOG_LEVEL=DEBUG

# Development entrypoint
CMD ["python3", "-m", "uvicorn", "chatterpi_ai.web.app:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# =============================================================================
# PRODUCTION STAGE - Optimized production image
# =============================================================================
FROM ${PLATFORM}-deps AS production

ARG PLATFORM

# Copy installed dependencies from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY --chown=chatterpi:chatterpi . /app

# Download YOLO model during build
RUN python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')" || echo "YOLO model download skipped"

# Switch to app user
USER chatterpi

# Create startup script
RUN echo '#!/bin/bash' > /app/entrypoint.sh && \
    echo 'set -e' >> /app/entrypoint.sh && \
    echo '' >> /app/entrypoint.sh && \
    echo '# Wait for hardware interfaces' >> /app/entrypoint.sh && \
    echo 'echo "Waiting for hardware interfaces..."' >> /app/entrypoint.sh && \
    echo 'sleep 2' >> /app/entrypoint.sh && \
    echo '' >> /app/entrypoint.sh && \
    echo '# Check I2C availability' >> /app/entrypoint.sh && \
    echo 'if [ -e /dev/i2c-1 ]; then' >> /app/entrypoint.sh && \
    echo '    echo "I2C interface available"' >> /app/entrypoint.sh && \
    echo 'else' >> /app/entrypoint.sh && \
    echo '    echo "Warning: I2C interface not found"' >> /app/entrypoint.sh && \
    echo 'fi' >> /app/entrypoint.sh && \
    echo '' >> /app/entrypoint.sh && \
    echo '# Check video device' >> /app/entrypoint.sh && \
    echo 'if [ -e /dev/video0 ]; then' >> /app/entrypoint.sh && \
    echo '    echo "Camera device available"' >> /app/entrypoint.sh && \
    echo 'else' >> /app/entrypoint.sh && \
    echo '    echo "Warning: Camera device not found"' >> /app/entrypoint.sh && \
    echo 'fi' >> /app/entrypoint.sh && \
    echo '' >> /app/entrypoint.sh && \
    echo '# Start the application' >> /app/entrypoint.sh && \
    echo 'exec python3 -m chatterpi_ai "$@"' >> /app/entrypoint.sh && \
    chmod +x /app/entrypoint.sh

# Production environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=America/New_York \
    LOG_LEVEL=INFO

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# Expose ports
EXPOSE 8000 9090

# Production entrypoint
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["--host", "0.0.0.0", "--port", "8000"]

# =============================================================================
# METADATA
# =============================================================================
LABEL org.opencontainers.image.title="ChatterPi AI" \
      org.opencontainers.image.description="AI-driven animatronic controller with OpenAI Realtime API" \
      org.opencontainers.image.version="2.0.0" \
      org.opencontainers.image.authors="Stephen Vorwerk" \
      org.opencontainers.image.source="https://github.com/ViennaMike/ChatterPi" \
      com.chatterpi.platform="${PLATFORM}"