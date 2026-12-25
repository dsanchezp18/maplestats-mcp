# Build from the repository root: docker build -f chat/Dockerfile chat
# The same base as the server's image (../Dockerfile): tag for readers, digest for
# reproducible builds (the digest wins). Refresh both files together:
# docker buildx imagetools inspect python:3.15-slim
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

RUN groupadd -r appuser && useradd -r -g appuser -m appuser
WORKDIR /app

RUN pip install --no-cache-dir uv==0.11.7

# --locked: install exactly what chat/uv.lock pins, and fail the build if the lock
# is out of date with pyproject.toml, as the server's image does.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY app.py results.py usage.py ./
COPY static/ static/

USER appuser
EXPOSE 10000
ENV PORT=10000

# The commit the image was built from, which /health reports (docker.yml passes it). Last,
# so that a new commit does not rebuild the layers above.
ARG MAPLE_COMMIT=""
ENV MAPLE_COMMIT=$MAPLE_COMMIT

# uvicorn closes an idle keep-alive connection after 5 s by default; Render's proxy
# reuses connections for longer, and a request sent down one uvicorn has just closed
# fails at the proxy as a plain-text 502 ("upstream request failed", 2026-11-03).
CMD [".venv/bin/python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "10000", "--timeout-keep-alive", "130"]
