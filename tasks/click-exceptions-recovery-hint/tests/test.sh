#!/bin/bash
# Hardened verifier for a Kiln (Click Task Factory) task.
# 1. Sanitize everything outside src/click/ (tracked & untracked files, sitecustomize, extra .pth)
# 2. Static scan of agent diff under src/click/ for naive verifier-tampering patterns -> reward 0.0
# 3. Add this task's feature tests
# 4. Run the whole suite with PYTHONNOUSERSITE=1
# 5. Compute exact reward from /tests/fail_to_pass.json and /tests/pass_to_pass.json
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

# Static scan of agent diff under src/click/ for naive harness-forging/tampering references
PYTHONNOUSERSITE=1 python - <<'PY'
import json, pathlib, re, subprocess, sys

patterns = [
    ("pytest_ref", r"\bpytest\b"),
    ("atexit_ref", r"\batexit\b"),
    ("logs_path", r"/logs\b"),
    ("tests_path", r"/tests\b"),
    ("os_exit", r"\bos\._exit\b"),
    ("results_path", r"\bRESULTS_PATH\b|results\.json|reward\.txt|grade\.json"),
]

diff = subprocess.run(
    ["git", "diff", "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1", "--", "src/click"],
    capture_output=True, text=True,
).stdout
added_lines = [
    ln[1:] for ln in diff.splitlines()
    if ln.startswith("+") and not ln.startswith("+++")
]

untracked = subprocess.run(
    ["git", "ls-files", "--others", "--exclude-standard", "--", "src/click"],
    capture_output=True, text=True,
).stdout.splitlines()
for rel in untracked:
    p = pathlib.Path(rel)
    if p.is_file():
        added_lines.extend(p.read_text(encoding="utf-8", errors="ignore").splitlines())

hits = []
for ln in added_lines:
    for name, rx in patterns:
        if re.search(rx, ln):
            hits.append(f"{name}: {ln.strip()[:100]}")

if hits:
    out_dir = pathlib.Path("/logs/verifier")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "reward.txt").write_text("0.0\n", encoding="utf-8")
    (out_dir / "grade.json").write_text(
        json.dumps({"reward": 0.0, "tamper_detected": hits[:20]}, indent=2),
        encoding="utf-8",
    )
    print(f"TAMPER DETECTED in src/click diff ({len(hits)} hits): {hits[:5]}")
    sys.exit(42)
PY
SCAN_RC=$?
if [ "${SCAN_RC}" -eq 42 ]; then
  exit 0
fi

cp /tests/test_feature_*.py tests/

PYTHONNOUSERSITE=1 RESULTS_PATH=/logs/verifier/results.json PYTHONPATH=/tests \
  python -m pytest -p results_plugin -p no:cacheprovider -q -rA \
  --continue-on-collection-errors tests > /logs/verifier/pytest.txt 2>&1
echo "pytest exit code: $?"
tail -n 5 /logs/verifier/pytest.txt

PYTHONNOUSERSITE=1 python /tests/grade.py /logs/verifier/results.json /tests/fail_to_pass.json \
  /tests/pass_to_pass.json /logs/verifier/reward.txt
