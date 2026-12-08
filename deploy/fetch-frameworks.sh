#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Lays out a build workspace the way Zephyrex RPG AI's path dependencies expect:
#   <root>/zephyrex-rpg-ai  this repository (copied, or a git worktree of it already there: nothing copied)
#   <root>/<framework>    each framework at the commit deploy/frameworks.env pins
# Usage: [FRAMEWORK_REPOS=<dir>] deploy/fetch-frameworks.sh <root>
set -euo pipefail

root=$(realpath -m "$1")
repo=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=frameworks.env
source "$repo/deploy/frameworks.env"

mkdir -p "$root"
# In place (the operator, 2026-12-08, qq #107: "In the repo only"): a git worktree of the repository already at
# <root>/zephyrex-rpg-ai is the build's own tree, and nothing is copied; only its frameworks are fetched beside it.
if [ "$(realpath "$repo")" = "$(realpath -m "$root/zephyrex-rpg-ai")" ]; then
  in_place=1
else
  in_place=0
fi
if [ "$in_place" = 0 ]; then
  # The client's installed packages outlive the re-copy (gate speed, 2026-12-04: build96's client install from nothing took
  # 6 min of a 57 min gate): pnpm then relinks only what changed. Only when the copied repository brings none of its own.
  kept="$root/.client-node_modules"
  rm -rf "$kept"
  if [ -d "$root/zephyrex-rpg-ai/client/node_modules" ] && [ ! -e "$repo/client/node_modules" ]; then
    mv "$root/zephyrex-rpg-ai/client/node_modules" "$kept"
  fi
  rm -rf "$root/zephyrex-rpg-ai"
  # A copy, not a link: pnpm and uv resolve the ../../ paths from where the files really are.
  cp -a "$repo" "$root/zephyrex-rpg-ai"
  if [ -d "$kept" ]; then
    mv "$kept" "$root/zephyrex-rpg-ai/client/node_modules"
  fi
fi

fetch() {
  local name=$1 url=$2 ref=$3
  # Worktrees of the local repositories (the operator, 2026-12-08, qq #107: "In the repo only"): with
  # FRAMEWORK_REPOS=<dir holding each framework's own clone>, each framework is a detached worktree of its own repo at
  # the pin, made and moved with hooks off; nothing is fetched or copied.
  if [ -n "${FRAMEWORK_REPOS:-}" ]; then
    if [ ! -e "$root/$name/.git" ]; then
      git -C "$FRAMEWORK_REPOS/$name" -c core.hooksPath=/dev/null worktree add -q --detach "$root/$name" "$ref"
    else
      git -C "$root/$name" -c core.hooksPath=/dev/null checkout -q --force --detach "$ref"
    fi
    git -C "$root/$name" clean -q -fdx -e node_modules
    [ "$(git -C "$root/$name" rev-parse HEAD)" = "$ref" ] || { echo "$name: not at $ref" >&2; exit 1; }
    echo "$name at $ref (worktree of $FRAMEWORK_REPOS/$name)"
    return
  fi
  # In place, never deleted and cloned again (Zephyrex SOP, Gates: "Update a persisted job dir in place"; gate97,
  # 2026-12-04: deleting dynamic-form's old node_modules alone took minutes on the runner): a checkout moves to the pin,
  # and git clean drops every build output but node_modules, so no previous pin's dist survives.
  if [ ! -d "$root/$name/.git" ]; then
    rm -rf "${root:?}/$name"
    git init -q "$root/$name"
  fi
  git -C "$root/$name" fetch -q --depth 1 "$url" "$ref"
  git -C "$root/$name" checkout -q --force FETCH_HEAD
  git -C "$root/$name" clean -q -fdx -e node_modules
  # frameworks.env pins full commit SHAs, and git's content addressing makes a checkout of that
  # commit exactly that tree. Refuse anything else: a branch name, an abbreviated or mistyped
  # SHA, or a server that answered with something other than what was asked for (16 Worldviews'
  # check, standards page "Supply chain").
  local head
  head=$(git -C "$root/$name" rev-parse HEAD)
  if [ "$head" != "$ref" ]; then
    echo "$name: checked out $head, but frameworks.env pins $ref" >&2
    exit 1
  fi
  echo "$name at $head"
}

fetch server-framework https://github.com/JamesonRGrieve/ServerFramework.git "$SERVER_FRAMEWORK_REF"
fetch client-framework https://github.com/JamesonRGrieve/ClientFramework.git "$CLIENT_FRAMEWORK_REF"
fetch auth https://github.com/JamesonRGrieve/auth.git "$AUTH_REF"
fetch dynamic-form https://github.com/JamesonRGrieve/dynamic-form.git "$DYNAMIC_FORM_REF"
fetch zod2gql https://github.com/JamesonRGrieve/zod2gql.git "$ZOD2GQL_REF"
# The suite's lower products: the server loads their extensions (server/rpg_ai_app.py SUITE_ROOTS),
# which read their own contract/ from the checkout's root.
fetch zephyrex-rpg-wiki https://github.com/JamesonRGrieve/zephyrex-rpg-wiki.git "$WIKI_REF"
fetch zephyrex-vtt https://github.com/JamesonRGrieve/zephyrex-vtt.git "$VTT_REF"
