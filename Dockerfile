FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 IFMS_DATA_DIR=/app/data PORT=8000 IFMS_REQUIRE_LIVE=1 IFMS_AUTO_REFRESH=0
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 ifms && mkdir -p /app/data && chown ifms:ifms /app/data
COPY --chown=ifms:ifms ifms ./ifms
COPY --chown=ifms:ifms source-data/lcgms.csv source-data/lcgms.provenance.json ./source-data/
COPY --chown=ifms:ifms bundled-data ./bundled-data
COPY --chown=ifms:ifms scripts/seed_live.py scripts/docker_start.sh ./scripts/
ENV IFMS_BUNDLED_POSTAL_FILE=/app/source-data/lcgms.csv
USER ifms
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/api/v1/ready',timeout=3)"
CMD ["sh","scripts/docker_start.sh"]
