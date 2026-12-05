#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Builds the server bundle that runs at /srv/zephyrex-rpg/server on prod-zephyrex-rpg:
#   python/    a standalone CPython (python-build-standalone): the CT's own Python is never used
#   venv/      the locked dependencies, the framework installed as an ordinary package
#   app/       rpg_ai_app.py and Zephyrex RPG AI's extensions
#   contract/  the shared contract (Contract.py reads it three levels above itself)
# Usage: deploy/build-server.sh <root laid out by fetch-frameworks.sh> <out>
set -euo pipefail

# The standalone CPython, pinned to one archive and its SHA-256 (python-build-standalone release
# 20260510, the build uv itself resolves for 3.11.15). The hash is the release's published
# SHA256SUMS, cross-checked against the archive Astral's mirror served (2026-11-20). A mismatch is
# refused; bumping Python means updating all three.
PYTHON_RELEASE=20260510
PYTHON_ARCHIVE="cpython-3.11.15+${PYTHON_RELEASE}-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PYTHON_SHA256=171dffd8c0f66e8a0725364a7428015b22fc18dd298b24f541392e17dd0e561f
PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON_RELEASE}/${PYTHON_ARCHIVE/+/%2B}"
# Where the bundle lives on the CT: the venv's pyvenv.cfg names its Python by this path.
INSTALL_DIR=/srv/zephyrex-rpg/server

root=$(realpath -m "$1")
out=$(realpath -m "$2")
repo="$root/zephyrex-rpg-ai"
server="$repo/server"

rm -rf "$out"
mkdir -p "$out"
archive="$out/.python.tar.gz"
curl -fsSL --retry 3 -o "$archive" "$PYTHON_URL"
if ! echo "$PYTHON_SHA256  $archive" | sha256sum --check --status; then
  echo "CPython archive does not match its pinned SHA-256: $(sha256sum "$archive" | cut -d' ' -f1)" >&2
  exit 1
fi
tar -xzf "$archive" -C "$out" # unpacks to $out/python
rm -f "$archive"

uv venv --relocatable --python "$out/python/bin/python3.11" "$out/venv"
# The framework is a path package at a fixed version (0.0.1), and uv keys its cached build on pyproject.toml alone, so
# a new framework checkout was served the old build: dev ran build100 on a framework without 6cadde8's keyset window,
# and a long chat's second page of lines never reached the page (run100's fennick, 2026-12-05). It is built afresh.
(cd "$server" && UV_PROJECT_ENVIRONMENT="$out/venv" uv sync --frozen --no-dev --no-editable --no-install-project \
  --reinstall-package zephyrex --python "$out/venv/bin/python")
# And the bundle carries exactly the checkout it was given: each module the wheel ships (its tests are left out) the
# same, byte for byte (its tests and conftest.py files are left out); any difference is refused.
modules() { (cd "$1" && find . -name "*.py" ! -name "*_test.py" ! -name conftest.py ! -path "*/tests/*" ! -path "*/__pycache__/*" -print0 | sort -z | xargs -0 sha256sum); }
installed=$(find "$out/venv/lib" -maxdepth 3 -type d -path "*/site-packages/zephyrex" | head -1)
if [ -z "$installed" ] || ! diff -q <(modules "$root/server-framework/src/zephyrex") <(modules "$installed") > /dev/null; then
  echo "The bundle's framework is not the checkout at $root/server-framework:" >&2
  diff <(modules "$root/server-framework/src/zephyrex") <(modules "${installed:-/nonexistent}") | head -5 >&2
  exit 1
fi
echo "framework in the bundle: the checkout at $(git -C "$root/server-framework" rev-parse --short HEAD 2> /dev/null || echo "?")"
# The venv finds its Python relative to itself, and records where that Python will be on the CT.
ln -sfn ../../python/bin/python3.11 "$out/venv/bin/python"
sed -i "s#^home = .*#home = $INSTALL_DIR/python/bin#" "$out/venv/pyvenv.cfg"

mkdir -p "$out/app"
cp "$server/rpg_ai_app.py" "$out/app/"
cp -a "$server/extensions" "$out/app/extensions"
cp -a "$repo/contract" "$out/contract"
# The suite's lower products, each laid out as its repository is (server/extensions beside contract/),
# so their own contract lookups (three levels above an extension's file) find them.
for product in zephyrex-rpg-wiki zephyrex-vtt; do
  mkdir -p "$out/app/suite/$product/server"
  cp -a "$root/$product/server/extensions" "$out/app/suite/$product/server/extensions"
  cp -a "$root/$product/contract" "$out/app/suite/$product/contract"
done
find "$out" -name "__pycache__" -prune -exec rm -rf {} +
find "$out/app" -name "*_test.py" -delete
echo "server bundle: $(du -sh "$out" | cut -f1)"
