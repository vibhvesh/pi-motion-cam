# Pi Motion Cam stream relay (Render free web service). Build context = repo root:
#   docker build -f relay/Dockerfile -t pmc-relay . && docker run -p 10000:10000 pmc-relay
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY relay/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && deno --version
COPY relay/*.py ./
COPY docs/streams.json ./streams.json
ENV PORT=10000 PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python", "app.py"]
