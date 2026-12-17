FROM python:3.12-slim

# git: apply patches / restore tests; less: needed by click's pager tests
RUN apt-get update \
    && apt-get install -y --no-install-recommends git less \
    && rm -rf /var/lib/apt/lists/*

# pallets/click 8.5.1 — single-commit shallow checkout (zero future history)
ARG BASE_COMMIT=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
RUN mkdir -p /app/click \
    && cd /app/click \
    && git init -q \
    && git remote add origin https://github.com/pallets/click.git \
    && git fetch --quiet --depth 1 origin "${BASE_COMMIT}" \
    && git -c advice.detachedHead=false checkout --quiet FETCH_HEAD \
    && git remote remove origin \
    && git gc --quiet --prune=now \
    && rm -rf .git/logs .git/refs/remotes .git/refs/tags .git/packed-refs \
    && test "$(git rev-parse HEAD)" = "${BASE_COMMIT}" \
    && test "$(git rev-list --all --count)" = "1"

RUN pip install --no-cache-dir -e /app/click pytest==8.4.1 \
    && python -c "import site, pathlib; sp = pathlib.Path(site.getsitepackages()[0]); pathlib.Path('/etc/kiln_pth_manifest.txt').write_text('\n'.join(sorted(p.name for p in sp.glob('*.pth'))) + '\n')"

WORKDIR /app/click
