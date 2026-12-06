FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/home/app SENTINEL_DB=/home/app/governance.sqlite3
RUN useradd --create-home --uid 1000 app
WORKDIR /srv/sentinelai
COPY sentinelai/requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY sentinelai/ .
USER app
RUN python prepare_classifier.py
EXPOSE 7860
CMD ["python", "-m", "uvicorn", "api:app", "--host", "0.0.0.0", "--port", "7860"]
