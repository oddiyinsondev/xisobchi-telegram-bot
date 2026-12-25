FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY xisobot ./xisobot
RUN pip install --no-cache-dir .
RUN useradd --create-home bot
USER bot
WORKDIR /home/bot
EXPOSE 8080
CMD ["python", "-m", "xisobot"]
