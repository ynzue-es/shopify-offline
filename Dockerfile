# Shopify Offline in a container: `docker compose up -d`, then http://127.0.0.1:8777.
#
# The base image is pinned by digest so a rebuild gives the same system; Dependabot
# or a manual `docker pull` bumps it on purpose, never by surprise.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# No .pyc files in a read-only filesystem, logs straight to `docker logs`.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NO_BROWSER=1 \
    HOST=0.0.0.0 \
    PORT=8777 \
    DATABASE=/data/orders.db

WORKDIR /app

# Dependencies first: this layer stays cached while the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Only what runs. .env (the key) and orders.db (customers) never enter the image:
# .dockerignore keeps them out, compose passes the key at run time.
COPY app.py core.py ./
COPY static/ static/

# An unprivileged user owning only /data: a flaw in the server can't touch the
# code or the system.
RUN useradd --system --uid 10001 --no-create-home app \
 && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8777

# Healthy = the page answers. Uses Python (no curl in a slim image), with the
# Host header the server accepts.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request as u; p=os.environ['PORT']; u.urlopen(u.Request(f'http://127.0.0.1:{p}/api/status', headers={'Host': f'127.0.0.1:{p}'}), timeout=4)"]

CMD ["python", "app.py"]
