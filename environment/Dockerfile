# Harbor environment image — reference only (NOT executed on the authoring host: no Docker / no make available).
# Native PostgreSQL 16.10 + Python 3.12 (Django 5.2.20 / psycopg[binary] 3.3.11) was used for every measured number.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client-16 && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
COPY task/initial/ /workspace/
RUN pip install --no-cache-dir -r requirements.txt

ENV PYTHONUTF8=1 PYTHONUNBUFFERED=1 \
    EMR_DB_HOST=db EMR_DB_PORT=5432 EMR_DB_USER=postgres EMR_DB_PASSWORD=postgres \
    EMR_DB_NAME=emr EMR_DEBUG=0
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py runserver 0.0.0.0:8000 --noreload"]
