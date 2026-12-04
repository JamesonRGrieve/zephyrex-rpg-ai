#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Builds the client bundle that runs at /srv/zephyrex-rpg/client on prod-zephyrex-rpg: the
# Next.js standalone server, minified JavaScript only (no TypeScript, no source maps). The
# framework packages are compiled from their checkouts first (compile-frameworks.sh), because
# rpg-ai installs them from there.
# Usage: deploy/build-client.sh <root laid out by fetch-frameworks.sh> <out>
# ZX_SET=<runner set dir> takes the framework packages prebuilt from that set (its pins must match frameworks.env).
# The deployment's build-time settings come from the environment (deploy/deploy.env in CI).
set -euo pipefail

root=$(realpath -m "$1")
out=$(realpath -m "$2")
client="$root/zephyrex-rpg-ai/client"
deploy=$(cd "$(dirname "$0")" && pwd)
: "${RPG_AI_VARIANT:?}" "${APP_URI:?}" "${RPG_AI_SERVER_URI:?}"
export CI=true NEXT_TELEMETRY_DISABLED=1
export pnpm_config_verify_deps_before_run=false pnpm_config_manage_package_manager_versions=false

# The framework packages: from a prebuilt runner set when ZX_SET names one whose MANIFEST matches every pin (Zephyrex SOP,
# Runner Store and Sets: "Copy a set's packages into the app with use-in"; gate speed, 2026-12-04: compiling them took
# 14 min of build96's 57 min gate), else compiled from the checkouts.
set_matches() {
  [ -n "${ZX_SET:-}" ] && [ -f "$ZX_SET/.DONE" ] && [ -f "$ZX_SET/MANIFEST" ] || return 1
  # shellcheck source=frameworks.env
  source "$deploy/frameworks.env"
  local manifest
  manifest=$(head -1 "$ZX_SET/MANIFEST")
  for pin in "client-framework=$CLIENT_FRAMEWORK_REF" "auth=$AUTH_REF" "dynamic-form=$DYNAMIC_FORM_REF" "zod2gql=$ZOD2GQL_REF"; do
    case " $manifest " in *" $pin "*) ;; *) echo "ZX_SET $ZX_SET doesn't carry $pin" >&2; return 1 ;; esac
  done
}
if set_matches; then
  from_set=1
  echo "frameworks from set $ZX_SET"
else
  from_set=0
  [ -n "${ZX_SET:-}" ] && { echo "ZX_SET given but unusable: refusing to fall back silently" >&2; exit 1; }
  "$(dirname "$0")/compile-frameworks.sh" "$root"
fi

cd "$client"
pnpm install --frozen-lockfile --prefer-offline
if [ "$from_set" = 1 ]; then
  "$ZX_SET/use-in.sh" "$client"
  # Every framework package an injected copy stamped with this set, or the build stops (use-in's own verify).
  /var/cache/runner/bin/use-in --verify "$ZX_SET" "$client"
fi
# The Prisma client first: the wiki's lite API compiles against it (its models are in prisma/schema).
pnpm exec prisma generate
# The wiki's pages, compiled from its pinned checkout against this app's dependencies.
"$deploy/compile-wiki.sh" "$root"
NODE_ENV=production NEXT_OUTPUT_STANDALONE=1 NEXT_DIST_DIR=.next-deploy ./node_modules/.bin/next build

# The standalone output is traced from the repository root (the build reads ../contract), so
# the server sits in its client/ directory, as in the container image.
rm -rf "$out"
mkdir -p "$out"
cp -a .next-deploy/standalone/. "$out/"
mkdir -p "$out/client/.next-deploy"
cp -a .next-deploy/static "$out/client/.next-deploy/static"
mkdir -p public
cp -a public "$out/client/public"
# Read from the working directory at request time by /docs/privacy.
mkdir -p "$out/client/src"
cp -a src/content "$out/client/src/content"
cp -a server-wrapper.js "$out/client/server-wrapper.js"
find "$out" -path "*/.next-deploy/*" -name "*.map" -delete
echo "client bundle: $(du -shL "$out" | cut -f1)"
