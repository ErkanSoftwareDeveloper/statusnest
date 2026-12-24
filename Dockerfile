FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

RUN useradd --system --no-create-home statusnest
USER statusnest

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
