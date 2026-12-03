#!/usr/bin/env bash
# Install a sword-word-builder release as the vendored wheel, and re-export requirements.txt.
#
#     scripts/update_swb.sh 0.2.5        (from the service folder or anywhere else)
#
# The library's repository is private, so Azure's remote build cannot fetch it. The release
# wheel is committed under vendor/ instead, next to requirements.txt, which installs it by
# path with its hash. This needs the GitHub CLI, logged in with access to the repository,
# and uv. scripts/update_swb.ps1 does the same on Windows. Both services carry this script
# unchanged; it acts on the service it sits in.
set -euo pipefail

REPO="youssefHassanSW/sword-word-builder"

fail() { echo "update_swb: $*" >&2; exit 1; }

[ $# -eq 1 ] || fail "usage: scripts/update_swb.sh <version>   e.g. 0.2.5"
VERSION="${1#v}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "'$1' is not a version like 0.2.5"

command -v gh >/dev/null 2>&1 || fail "the GitHub CLI (gh) is not installed: https://cli.github.com"
gh auth status >/dev/null 2>&1 || fail "gh is not logged in: run 'gh auth login' first"
command -v uv >/dev/null 2>&1 || fail "uv is not installed: https://docs.astral.sh/uv/"

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # the service folder
WHEEL="sword_word_builder-$VERSION-py3-none-any.whl"

# Download next to, not into, vendor/: a failed download leaves the current wheel in place.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
gh release download "v$VERSION" -R "$REPO" -p "*.whl" -D "$TMP" \
    || fail "could not download release v$VERSION from $REPO"
[ -f "$TMP/$WHEEL" ] || fail "release v$VERSION has no $WHEEL"

mkdir -p "$PROJECT/vendor"
rm -f "$PROJECT"/vendor/sword_word_builder-*.whl
mv "$TMP/$WHEEL" "$PROJECT/vendor/$WHEEL"

(cd "$PROJECT" && uv add "./vendor/$WHEEL")

# The same command as the header of requirements.txt, run from the service folder.
(cd "$PROJECT" && uv export --extra api --extra azure --no-dev --no-emit-project \
    --format requirements-txt --quiet -o requirements.txt)

echo "update_swb: sword-word-builder $VERSION installed from vendor/$WHEEL"
echo "update_swb: run the tests, then commit vendor/, pyproject.toml, uv.lock and requirements.txt"
