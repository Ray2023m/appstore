FROM python:3.12-alpine
RUN pip install --no-cache-dir lark-oapi==1.10.0
WORKDIR /app
COPY app.py .
USER nobody
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8767/health', timeout=3)"
CMD ["python3", "app.py"]
