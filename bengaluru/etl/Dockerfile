# Build context: repository root (shares ./common with the API)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data NUMBA_CACHE_DIR=/data/numba
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY etl/requirements.txt .
RUN pip install -r requirements.txt
RUN python -c "import rasterio"

COPY common ./common
COPY etl/etl ./etl
COPY etl/tests ./tests

VOLUME /data
ENTRYPOINT ["python", "-m", "etl"]
CMD ["bootstrap"]
