#!/usr/bin/env bash
# Cuts a release: bump the version, run the tests, commit, tag and push.
# The tag push triggers .github/workflows/release.yml, which builds the
# wheel and sdist, attaches them to a GitHub release, and publishes to
# PyPI when the PYPI_PUBLISH repository variable is 'true'.
# Usage: scripts/release.sh <version> [--dry-run]
set -euo pipefail
cd "$(dirname "$0")/.."

version="${1:?usage: scripts/release.sh <version> [--dry-run]}"
version="${version#v}"
dry="${2:-}"

case "$version" in
  *[!0-9A-Za-z.]*|"") echo "error: invalid version '$version'" >&2; exit 2 ;;
esac

branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" != "main" ]; then echo "error: releases are cut from main (on: $branch)" >&2; exit 2; fi
if [ -n "$(git status --porcelain)" ]; then echo "error: working tree is not clean" >&2; exit 2; fi
if git rev-parse "v$version" >/dev/null 2>&1; then echo "error: tag v$version already exists" >&2; exit 2; fi
git fetch -q origin main
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then echo "error: main is not up to date with origin/main" >&2; exit 2; fi

echo "== tests"
uv run tests/test_packaging.py
uv run tests/test_engine.py
uv run tests/test_api.py
uv run tests/test_scores.py
uv run tests/test_cli.py

if [ "$dry" = "--dry-run" ]; then
  out=$(mktemp -d)
  echo "== dry run: building into $out, no git change"
  uv build --out-dir "$out"
  uvx twine check "$out"/*
  echo "dry run OK — would bump to $version, commit, tag v$version and push"
  exit 0
fi

echo "== bump $version"
uv version "$version"
git commit -qam "chore(release): v$version"
git push origin main
git tag "v$version"
git push origin "v$version"
echo "tagged v$version — watch .github/workflows/release.yml build and publish it"
