FROM python:3.12-slim

# uv — szybki resolver/installer zależności
RUN pip install --no-cache-dir uv

WORKDIR /app

# Najpierw same manifesty — lepsze cache'owanie warstw Dockera
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Kod aplikacji i migracje
COPY app/ ./app/
COPY migrations/ ./migrations/

EXPOSE 8080

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
