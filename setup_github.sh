#!/usr/bin/env bash
# One-shot GitHub setup for fortran-audit.
#
# Run `gh auth login` first - that step needs your credentials, so it has to be you.
# Then just:  ./setup_github.sh
#
# The username is read from your authenticated session, so there is no placeholder
# to forget to replace. Safe to re-run: an existing repo is updated, not recreated.

set -euo pipefail

REPO_NAME="${1:-fortran-audit}"

DESCRIPTION="Find the latent bugs in legacy Fortran before they find you. A zero-dependency static modernisation audit: silent column-72 truncation, implicit SAVE, EQUIVALENCE aliasing, missing IMPLICIT NONE."

if ! gh auth status >/dev/null 2>&1; then
  echo "Not logged in. Run:  gh auth login" >&2
  exit 1
fi

OWNER="$(gh api user --jq '.login')"
SLUG="${OWNER}/${REPO_NAME}"
echo "==> Authenticated as ${OWNER}"

if gh repo view "${SLUG}" >/dev/null 2>&1; then
  echo "==> ${SLUG} already exists - updating it"
  git remote get-url origin >/dev/null 2>&1 \
    || git remote add origin "https://github.com/${SLUG}.git"
  git push -u origin HEAD
else
  echo "==> Creating public repository ${SLUG}"
  gh repo create "${REPO_NAME}" \
    --public \
    --source=. \
    --remote=origin \
    --description "${DESCRIPTION}" \
    --push
fi

echo "==> Setting description and topics"
gh repo edit "${SLUG}" \
  --description "${DESCRIPTION}" \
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

echo "==> Done: https://github.com/${SLUG}"
