FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8

RUN apt-get update && apt-get install -y ffmpeg curl && \
    pip install --upgrade pip

WORKDIR /convertinitlab
COPY . /convertinitlab

RUN pip install --upgrade pip
RUN pip install -r requirements.txt
RUN pip install --upgrade yt-dlp