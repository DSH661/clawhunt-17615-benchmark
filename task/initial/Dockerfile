FROM python:3.12-slim
WORKDIR /workspace
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 \
    EMR_DB_HOST=db EMR_DB_PORT=5432 EMR_DB_USER=postgres EMR_DB_PASSWORD=postgres \
    EMR_DB_NAME=emr EMR_DEBUG=0
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000", "--noreload"]
