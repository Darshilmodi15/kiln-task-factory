#!/bin/bash
# Apply the reference implementation (solution/reference.patch) to the repository.
set -euo pipefail
SOLUTION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd {{REPO_DIR}}
git apply --whitespace=nowarn "${SOLUTION_DIR}/reference.patch"
