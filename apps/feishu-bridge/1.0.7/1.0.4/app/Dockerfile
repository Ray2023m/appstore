FROM python:3.12-alpine
RUN pip install --no-cache-dir lark-oapi==1.10.0
WORKDIR /app
COPY app.py .
CMD ["python3", "app.py"]
