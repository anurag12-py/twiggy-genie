FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 twiggy && mkdir -p /app/storage && chown -R twiggy:twiggy /app/storage
COPY . .
USER twiggy
ENV PORT=8000 TWIGGY_DB=/app/storage/twiggy.sqlite3 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT}"]
