FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/home/app SENTINEL_DB=/home/app/governance.sqlite3
RUN useradd --create-home --uid 1000 app
WORKDIR /srv/sentinelai
COPY sentinelai/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sentinelai/ .
USER app
RUN python prepare_classifier.py
EXPOSE 7860
CMD ["python", "-m", "uvicorn", "api:app", "--host", "0.0.0.0", "--port", "7860"]
