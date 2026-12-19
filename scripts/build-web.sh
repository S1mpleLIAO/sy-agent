#!/usr/bin/env bash
# Pass the offline assembly directory. The KnowWork web dependencies must be present.
set -euo pipefail
cd "$1"
base=$PWD
app=$base/frappe/procurement/senyuan
cfg=$base/knowwork/config/sy-settings.json
cd knowwork/src/web
test -x node_modules/.bin/esbuild
VITE_SY_PARENT_ORIGIN=$(node -p 'require(process.argv[1]).frappe' "$cfg")
VITE_SY_UPLOAD_MB=$(node -p 'require(process.argv[1]).upload_mb' "$cfg")
export VITE_SY_PARENT_ORIGIN VITE_SY_UPLOAD_MB KNOWWORK_WEB_EXTENSIONS="$PWD/sy/src/index.ts"
# Keep module paths identical to ./manage frappe in the generated bundle.
(cd "$app" && "$base/knowwork/src/web/node_modules/.bin/esbuild" frontend/main.js --bundle --charset=utf8 --format=iife --target=es2022 --outfile=public/workbench.js)
node_modules/.bin/tsc -p tsconfig.sy.json --noEmit
node_modules/.bin/vite build --config vite.sy.config.ts
node_modules/.bin/vite build --config vite.widget.config.ts
test -s dist/sy.html
grep -Fq "$VITE_SY_PARENT_ORIGIN" dist/assets/sy-*.js
echo 'PASS procurement, extension and KnowWork widget'
