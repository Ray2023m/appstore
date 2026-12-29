FROM python:3.15-alpine
WORKDIR /app
COPY app.py .
ENV PORT=8766
EXPOSE 8766
USER nobody
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/health', timeout=3)"
CMD ["python", "app.py"]
