#!/bin/bash
# Verifier for a Click Task Factory task.
# 1. restore click's original tests (the solver must not edit them)
# 2. add this task's feature tests
# 3. run the whole suite, record every test outcome, compute reward from
#    tests/fail_to_pass.json and tests/pass_to_pass.json
set -u
BASE_COMMIT="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
mkdir -p /logs/verifier
cd /app/click

git checkout --quiet "${BASE_COMMIT}" -- tests
cp /tests/test_feature_*.py tests/

RESULTS_PATH=/logs/verifier/results.json PYTHONPATH=/tests \
  python -m pytest -p results_plugin -p no:cacheprovider -q -rA \
  --continue-on-collection-errors tests > /logs/verifier/pytest.txt 2>&1
echo "pytest exit code: $?"
tail -n 5 /logs/verifier/pytest.txt

python /tests/grade.py /logs/verifier/results.json /tests/fail_to_pass.json \
  /tests/pass_to_pass.json /logs/verifier/reward.txt
