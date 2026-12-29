FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt
COPY src/ src/
COPY service/ service/
COPY sql/ sql/
COPY web/ web/
RUN useradd --create-home --uid 10001 mobility
USER mobility
EXPOSE 8000
CMD ["uvicorn","service.api:app","--host","0.0.0.0","--port","8000"]
