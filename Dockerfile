FROM mcr.microsoft.com/playwright/python:v1.50.0-noble

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV HOST=0.0.0.0
ENV PORT=8765
ENV HEADLESS=true
ENV DATA_DIR=/data

EXPOSE 8765

CMD ["python3", "gui.py"]
