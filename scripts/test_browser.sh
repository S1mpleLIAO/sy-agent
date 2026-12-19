#!/usr/bin/env bash
# Run Chromium against mocks only. No customer uploads, model calls or network access.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
: "${WEB_DIST:?Set WEB_DIST to the compiled KnowWork web/dist directory}"
: "${PLAYWRIGHT_PACKAGE:?Set PLAYWRIGHT_PACKAGE to the Playwright package directory}"
: "${TEST_IMAGE:=frappe/erpnext:v16.64.0}"
test -f "$WEB_DIST/sy.html"
test -f "$PLAYWRIGHT_PACKAGE/package.json"
app="$repo/apps/procurement/senyuan"
for suite in manual chat manual-missing chat-missing manual-batch chat-batch manual-progress chat-scope; do
    echo "验证 $suite"
    docker run --pull=never --rm --network none --entrypoint node -e TEST_FRAPPE_ORIGIN \
      -v "$PLAYWRIGHT_PACKAGE:/pw:ro" \
      -v "$WEB_DIST:/web:ro" \
      -v "$app/public:/static:ro" \
      -v "$app/www:/suite:ro" \
      -v "$repo/tests/browser/$suite.cjs:/ui.cjs:ro" \
      "$TEST_IMAGE" /ui.cjs
done
