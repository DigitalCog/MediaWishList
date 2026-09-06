# TODO 47: this image has no USER directive, so it runs as root with no
# real reason to - standard hardening for a self-hosted app would add a
# dedicated non-root user (and figure out how that interacts with the
# /config and /assets volume permissions, e.g. Unraid's PUID/PGID convention).
#
# TODO 48: no .dockerignore exists, so the build context includes .git,
# .venv, data/, etc. Not a security issue (COPY below only pulls in
# specific paths, never `COPY . .`), just slower builds/larger context
# than necessary.
FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic.ini .
COPY migrations ./migrations

ENV DATA_DIR=/config
ENV ASSET_DIR=/assets
VOLUME ["/config", "/assets"]

EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
