#!/usr/bin/env bash
# One-shot GitHub setup for fortran-audit.
#
# Run `gh auth login` first — that step needs your credentials, so it has to be you.
# Then: ./setup_github.sh <github-username> [repo-name]

set -euo pipefail

USER_NAME="${1:?usage: ./setup_github.sh <github-username> [repo-name]}"
REPO_NAME="${2:-fortran-audit}"

if ! gh auth status >/dev/null 2>&1; then
  echo "Not logged in. Run:  gh auth login" >&2
  exit 1
fi

echo "==> Creating public repository ${USER_NAME}/${REPO_NAME}"
gh repo create "${REPO_NAME}" \
  --public \
  --source=. \
  --remote=origin \
  --description "Find the latent bugs in legacy Fortran before they find you. A zero-dependency static modernisation audit: silent column-72 truncation, implicit SAVE, EQUIVALENCE aliasing, missing IMPLICIT NONE." \
  --push

echo "==> Tagging topics so the right people find it"
gh repo edit "${USER_NAME}/${REPO_NAME}" \
  --add-topic fortran \
  --add-topic static-analysis \
  --add-topic legacy-code \
  --add-topic scientific-computing \
  --add-topic hpc \
  --add-topic fortran77 \
  --add-topic modernization \
  --add-topic code-quality \
  --enable-issues \
  --enable-wiki=false

echo "==> Done."
gh repo view "${USER_NAME}/${REPO_NAME}" --web >/dev/null 2>&1 || true
echo "Repository: https://github.com/${USER_NAME}/${REPO_NAME}"
