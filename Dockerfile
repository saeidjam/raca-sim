# Reproduces the companion results: docker build -t raca-sim . && docker run --rm raca-sim
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .
CMD ["sh", "-c", "raca run all --out /app/results && raca verify --strict --out /app/results"]
