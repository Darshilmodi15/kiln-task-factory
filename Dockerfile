# Root Dockerfile for Click Task Factory (offline replay & live runs via Docker socket).
# All base images, apt packages, and Python packages are pinned to exact versions.
#
# Requires a running Docker daemon on the host with /var/run/docker.sock mounted.
#
# Quick replay (revalidates the 5 selected tasks only, no API keys):
#   docker build -t click-task-factory:latest .
#   rm -rf replay_quick && mkdir -p replay_quick
#   docker run --rm \
#     -v /var/run/docker.sock:/var/run/docker.sock \
#     -v "$PWD:$PWD" -w "$PWD" \
#     -e FACTORY_LLM_MODE=replay \
#     click-task-factory:latest \
#     factory --out-dir "$PWD/replay_quick" --seed 42 run --quick
#
# Full replay (all candidates from an empty output folder, no API keys):
#   rm -rf replay_out && mkdir -p replay_out
#   docker run --rm \
#     -v /var/run/docker.sock:/var/run/docker.sock \
#     -v "$PWD:$PWD" -w "$PWD" \
#     -e FACTORY_LLM_MODE=replay \
#     click-task-factory:latest \
#     factory --out-dir "$PWD/replay_out" --seed 42 run --no-fetch

FROM docker:27.5.1-cli AS dockercli

FROM python:3.12.16-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       git=1:2.47.3-0+deb13u1 \
       ca-certificates=20250419+deb13u1 \
       less=668-1 \
    && rm -rf /var/lib/apt/lists/*

# Docker CLI + Compose v2 plugin (talks to mounted /var/run/docker.sock)
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=dockercli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

RUN pip install --no-cache-dir \
    harbor==0.25.0 \
    pytest==8.4.1 \
    hatchling==1.33.0

WORKDIR /app
COPY pyproject.toml ./
COPY factory ./factory
COPY tests_factory ./tests_factory

RUN pip install --no-cache-dir --no-build-isolation --no-deps . \
    && git config --global --add safe.directory '*'

CMD ["factory", "--help"]
