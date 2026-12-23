FROM python:3.12-slim AS base
WORKDIR /app
RUN pip install uv
# Install exactly what uv.lock pins, so the image matches what CI tested.
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project -o /tmp/requirements.txt && \
    uv pip install --system -r /tmp/requirements.txt
RUN adduser --disabled-password --gecos '' --uid 1000 appuser && \
    mkdir -p /app/data && chown -R appuser:appuser /app/data

FROM base AS dev
RUN uv export --frozen --extra dev --no-emit-project -o /tmp/requirements-dev.txt && \
    uv pip install --system -r /tmp/requirements-dev.txt
COPY . .
RUN chown -R appuser:appuser /app
USER appuser
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS prod
COPY . .
RUN chown -R appuser:appuser /app
USER appuser
CMD ["sh", "-c", "python -m alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
