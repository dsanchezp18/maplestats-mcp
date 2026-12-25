# Tag for readers, digest for reproducible builds (the digest wins). Refresh both
# together: docker buildx imagetools inspect python:3.15-slim
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

RUN groupadd -r appuser && useradd -r -g appuser -m appuser

WORKDIR /app

# OCR for scanned PDFs (MAPLE_OCR=1, shared/ocr.py): the tesseract program with its English
# and French data, from Debian. Without recommended packages the CI build of 2026-11-17
# installed 71 packages (33.6 MB to download, 107 MB on disk): Tesseract 5.5.0 and
# Leptonica 1.84.1, with Debian's tessdata 4.1.0 files for eng, fra and osd. The base image
# is pinned by digest but apt installs what Debian holds on the day of the build, so the
# version is not reproducible (pinning tesseract-ocr=5.5.0-1+b1 would fail the day Debian
# replaces it, and snapshot.debian.org is the way to freeze it if that ever matters): the
# build prints the version, and fails if the English or French data are missing. A 512 MB
# host that leaves MAPLE_OCR off never starts the program.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra \
    && rm -rf /var/lib/apt/lists/* \
    && tesseract --version \
    && tesseract --list-langs 2>&1 | grep -qx eng \
    && tesseract --list-langs 2>&1 | grep -qx fra

# Pinned: an unpinned uv could read uv.lock differently from the version that wrote it.
RUN pip install --no-cache-dir uv==0.11.7

COPY pyproject.toml uv.lock README.md ./
COPY src/ src/

# --locked fails the build if uv.lock is out of date with pyproject.toml,
# rather than silently resolving different versions than were tested. The ocr extra is
# pypdfium2 (a 4 MB wheel, no numpy or Pillow), which draws the pages Tesseract reads.
RUN uv sync --locked --no-dev --extra ocr

# PUMF, CIPO patent, StatCan open-database (LODE) and CBSA tariff caches; named
# volumes mounted here inherit this owner. docker-compose.yml points
# MAPLE_CBSA_TARIFF_CACHE_DIR at /data/cbsa_tariff, which a root-owned /data made
# unwritable for appuser, so every cbsa_tariff_ tool failed there.
# /data/usage holds the /stats counts when MAPLE_USAGE_STATS_FILE points there, and
# /data/census the census profile's values when MAPLE_CENSUS_CACHE_DIR does.
RUN mkdir -p /data/pumf /data/ip_horizons /data/lode /data/cbsa_tariff /data/usage /data/census \
    && chown appuser:appuser /data/pumf /data/ip_horizons /data/lode /data/cbsa_tariff /data/usage \
        /data/census

USER appuser

EXPOSE 8000

ENV MAPLE_HOST=0.0.0.0
ENV MAPLE_PORT=8000
ENV MAPLE_TRANSPORT=http
# The image listens on every interface, so it refuses to start without
# MAPLE_AUTH_TOKEN unless a deployment opts out on purpose
# (MAPLE_REQUIRE_AUTH=0: render.yaml and the Azure deploy in docker.yml).
ENV MAPLE_REQUIRE_AUTH=1

# Probes whichever scheme the server is actually serving: with
# MAPLE_SSL_CERTFILE set, uvicorn terminates TLS and plain http fails.
# Certificate verification is skipped because this only checks liveness
# of the local process, whose cert need not name "localhost".
# The start period covers MAPLE_PRELOAD (on over HTTP): /health answers only once
# every module is imported, 8-14 s on a laptop and slower on a small instance.
HEALTHCHECK --interval=30s --timeout=10s --retries=3 --start-period=120s CMD python -c "import os, ssl, urllib.request; scheme = 'https' if os.environ.get('MAPLE_SSL_CERTFILE') else 'http'; urllib.request.urlopen(scheme + '://localhost:' + os.environ.get('MAPLE_PORT', '8000') + '/health', context=ssl._create_unverified_context(), timeout=5)"

# The commit the image was built from, which /health reports (docker.yml passes it). Last,
# so that a new commit does not rebuild the layers above.
ARG MAPLE_COMMIT=""
ENV MAPLE_COMMIT=$MAPLE_COMMIT

# Run the synced virtualenv directly: `uv run` would re-check (and could
# try to re-sync) the environment on every container start.
CMD [".venv/bin/python", "-m", "maplestats_mcp"]
