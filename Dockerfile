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

# The app runs as PUID:PGID, not root - docker-entrypoint.sh chowns the
# volumes to that user and drops privileges. Defaults to Unraid's
# nobody:users.
ENV PUID=99
ENV PGID=100
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/
ENTRYPOINT ["docker-entrypoint.sh"]

EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
