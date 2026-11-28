FROM python:3.12-slim

# git: apply patches / restore tests; less: needed by click's pager tests
RUN apt-get update \
    && apt-get install -y --no-install-recommends git less \
    && rm -rf /var/lib/apt/lists/*

# pallets/click 8.5.1
ARG BASE_COMMIT=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
RUN git clone --quiet https://github.com/pallets/click.git /app/click \
    && cd /app/click \
    && git -c advice.detachedHead=false checkout --quiet "${BASE_COMMIT}" \
    && test "$(git rev-parse HEAD)" = "${BASE_COMMIT}"

RUN pip install --no-cache-dir -e /app/click pytest==8.4.1

WORKDIR /app/click
