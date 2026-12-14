FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV FLASK_ENV=production

# System dependencies — netcat-openbsd required by entrypoint Redis check
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    postgresql-client \
    redis-tools \
    netcat-openbsd \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (layer cache friendly)
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# Create non-root user
RUN adduser --disabled-password --gecos '' appuser

# Copy entrypoint as root so chmod works
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

# Copy app code and set ownership
COPY --chown=appuser:appuser . /app/

# Precompile bytecode so cold container starts do not have to compile every
# module on the throttled runtime. PYTHONDONTWRITEBYTECODE only prevents new
# writes; existing .pyc files are still read.
RUN python -m compileall -q app

# Create dirs while still root, then give to appuser
RUN mkdir -p /app/logs /app/uploads /app/backups /app/static \
    && chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:5000/health || exit 1

ENTRYPOINT ["/docker-entrypoint.sh"]
