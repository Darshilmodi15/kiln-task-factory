FROM python:3.12-slim

# git: apply patches / restore tests; less: needed by click's pager tests
RUN apt-get update \
    && apt-get install -y --no-install-recommends git less \
    && rm -rf /var/lib/apt/lists/*

# {{REPO_NAME}} {{BASE_TAG}}
ARG BASE_COMMIT={{BASE_COMMIT}}
RUN git clone --quiet {{REPO_URL}} {{REPO_DIR}} \
    && cd {{REPO_DIR}} \
    && git -c advice.detachedHead=false checkout --quiet "${BASE_COMMIT}" \
    && test "$(git rev-parse HEAD)" = "${BASE_COMMIT}"

RUN pip install --no-cache-dir -e {{REPO_DIR}} pytest==8.4.1

WORKDIR {{REPO_DIR}}
