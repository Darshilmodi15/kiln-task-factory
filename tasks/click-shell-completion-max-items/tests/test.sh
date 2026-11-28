#!/bin/bash
# Hardened verifier for a Kiln (Click Task Factory) task.
# 1. Sanitize everything outside src/click/ (tracked & untracked files, sitecustomize, extra .pth)
# 2. Add this task's feature tests
# 3. Run the whole suite with PYTHONNOUSERSITE=1 and -o addopts=""
# 4. Compute exact reward from /tests/fail_to_pass.json and /tests/pass_to_pass.json
set -u
BASE_COMMIT="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
mkdir -p /logs/verifier
cd /app/click

# Restore every tracked file outside src/click/ (tests/, pyproject.toml, setup.cfg, etc.)
git checkout --quiet "${BASE_COMMIT}" -- ':!src/click'
# Remove any untracked files outside src/click/ (root conftest.py, pytest.ini, sitecustomize.py, etc.)
git clean -fdx -q -e 'src/click/'

# Strip any injected sitecustomize.py, usercustomize.py, or unauthorized .pth files in site-packages
python - <<'PY'
import pathlib, site
sp = pathlib.Path(site.getsitepackages()[0])
allowed = set()
manifest = pathlib.Path("/etc/kiln_pth_manifest.txt")
if manifest.is_file():
    allowed = {ln.strip() for ln in manifest.read_text().splitlines() if ln.strip()}
for name in ("sitecustomize.py", "usercustomize.py"):
    p = sp / name
    if p.exists():
        p.unlink()
if allowed:
    for pth in sp.glob("*.pth"):
        if pth.name not in allowed:
            pth.unlink()
PY

cp /tests/test_feature_*.py tests/

PYTHONNOUSERSITE=1 RESULTS_PATH=/logs/verifier/results.json PYTHONPATH=/tests \
  python -m pytest -p results_plugin -p no:cacheprovider -q -rA \
  --continue-on-collection-errors tests > /logs/verifier/pytest.txt 2>&1
echo "pytest exit code: $?"
tail -n 5 /logs/verifier/pytest.txt

PYTHONNOUSERSITE=1 python /tests/grade.py /logs/verifier/results.json /tests/fail_to_pass.json \
  /tests/pass_to_pass.json /logs/verifier/reward.txt
