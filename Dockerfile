FROM python:3.12-alpine

WORKDIR /app

# Install icoutils for EXE icon extraction (wrestool), p7zip for DMG parsing
RUN apk add --no-cache icoutils p7zip

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

RUN mkdir -p /data/uploads

VOLUME ["/data"]
EXPOSE 8000

ENV DATA_DIR=/data
ENV UPLOAD_DIR=/data/uploads

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
