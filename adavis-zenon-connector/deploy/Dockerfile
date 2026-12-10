# ADAVIS Zenon SCADA Connector Container
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Install python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy connector codebase
COPY . .

# Environment Defaults
ENV PYTHONUNBUFFERED=1 \
    LOG_LEVEL=INFO \
    CONTINUOUS_RUN=true \
    POLL_INTERVAL_SECONDS=60

# Mount points for host Zenon SCADA folder and state persistence
VOLUME ["/scada_data", "/app/data", "/app/logs"]

CMD ["python", "main.py"]
