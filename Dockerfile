FROM python:3.10-slim

# Set Indian Standard Time (IST) so alarms, schedules & greetings match local time
ENV TZ=Asia/Kolkata \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=7860 \
    HOME=/home/user \
    PATH="/home/user/.local/bin:$PATH"

# Install system dependencies: curl, zstd (for Ollama), espeak-ng (for Linux TTS voice replies), ffmpeg (for Whisper)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    zstd \
    ffmpeg \
    espeak-ng \
    libespeak1 \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

# Install Ollama inside the 16GB RAM container so RUDRA runs 100% free with zero paid API keys
RUN curl -fsSL https://ollama.com/install.sh | sh

# Create non-root user (UID 1000 is required by Hugging Face Spaces Docker runtime)
RUN useradd -m -u 1000 user

WORKDIR /app

# Install Python dependencies
COPY --chown=user:user apps/backend/requirements.txt /app/apps/backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/apps/backend/requirements.txt

# Copy project files
COPY --chown=user:user apps/backend /app/apps/backend
COPY --chown=user:user docker/entrypoint.sh /app/docker/entrypoint.sh
RUN chmod +x /app/docker/entrypoint.sh && \
    mkdir -p /app/apps/backend/data && \
    chown -R user:user /app /home/user

USER user

EXPOSE 7860

CMD ["/app/docker/entrypoint.sh"]

