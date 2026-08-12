FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY extraction/extract_stripe.py extraction/extract_stripe.py

ENTRYPOINT ["python", "extraction/extract_stripe.py"]
