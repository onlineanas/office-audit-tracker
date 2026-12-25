FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 AUDIT_TRACKER_DATA=/data
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt
COPY app app
COPY manage.py .
RUN useradd --system --uid 10001 tracker && install -d -o tracker -m 700 /data
USER tracker
VOLUME /data
EXPOSE 8443 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import ssl, urllib.request as u; u.urlopen('https://localhost:8443/healthz', context=ssl._create_unverified_context(), timeout=4)"]
CMD ["python", "manage.py", "run"]
