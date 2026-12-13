FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Put gateway scripts in /app/ and client files in /app/client/ (exact original paths)
COPY src/ /app/
COPY src/client/ /app/client/
COPY target/ /app/target/
