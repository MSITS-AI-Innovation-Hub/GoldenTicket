# ---------- Stage 1: Builder ----------
FROM python:3.11-slim AS builder
WORKDIR /app
# Layer caching: copy requirements FIRST, install, THEN copy source
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---------- Stage 2: Runtime ----------
FROM python:3.11-slim
# Security: run as non-root
RUN useradd --create-home appuser
WORKDIR /app
# Copy only the installed packages from builder
COPY --from=builder /install /usr/local
# Copy application source
COPY backend/ ./backend/
# Never bake secrets into the image
# AWS keys come from: docker run --env-file .env ...
USER appuser
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
