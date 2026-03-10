FROM python:3.12-slim

# Set working directory
WORKDIR /app

# Install system dependencies + dos2unix to fix Windows line endings
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ca-certificates \
    dos2unix \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install GitHub CLI
RUN mkdir -p /usr/share/keyrings && \
    curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg > /usr/share/keyrings/githubcli-archive-keyring.gpg && \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list && \
    apt-get update && apt-get install -y --no-install-recommends gh && \
    rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY bot/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy orchestrator library and install it as a package
COPY orchestrator_lib/ ./orchestrator_lib/
RUN cd orchestrator_lib && pip install --no-cache-dir -e . && cd ..

# Copy worker loop script
COPY worker_loop.py /app/worker_loop.py

# Copy Telegram listener script
COPY telegram_listener.py /app/telegram_listener.py

# Copy entrypoint script, fix line endings, and make executable
COPY bot/entrypoint.sh /app/entrypoint.sh
RUN dos2unix /app/entrypoint.sh && chmod +x /app/entrypoint.sh

# Create directories for state files
RUN mkdir -p /tmp /repo && chmod 777 /tmp /repo

# Default entrypoint (can be overridden)
ENTRYPOINT ["/app/entrypoint.sh"]
CMD []

# Fix git safe.directory (runs as root)
RUN git config --global --add safe.directory /repo
