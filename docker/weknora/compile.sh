#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
src=${WK_SOURCE:-$PWD/frameworks/weknora}
d=$PWD/runtime/weknora/build
mkdir -p "$d"/{gomod,gocache,out,cargo,rustsrc/third_party}
goimage=$WK_BUILDER
rustimage=m.daocloud.io/docker.io/library/rust:bookworm@sha256:ee8a3230f0354f37138a93947f3e75893448215e160623e125340aa2da114b1d
if [[ ! -s "$d/rustsrc/third_party/anydoc-go/lib/linux_amd64_gnu/libanydoc_go.a" || "$(cat "$d/rustsrc/version" 2>/dev/null)" != "$REVISION" ]]; then
  cp -r "$src/third_party/anydoc-go" "$d/rustsrc/third_party/"
  cp -r "$src/scripts" "$d/rustsrc/"
  docker run --rm --network host -e https_proxy -e http_proxy -e CARGO_BUILD_JOBS=8 -e CARGO_NET_RETRY=4 -v "$d/cargo:/usr/local/cargo/registry" -v "$d/rustsrc:/app" -w /app "$rustimage" bash scripts/build-anydoc-lib.sh
  echo "$REVISION" > "$d/rustsrc/version"
fi
hook=internal/agent/tools/mcp_tool.go
qa=internal/handler/session/qa.go
python3 docker/weknora/with_session.py "$src/$hook" "$d/sy_mcp_tool.go" "$src/$qa" "$d/sy_qa.go"
docker run --rm --network host -v "$d/sy_qa.go:/app/$qa:ro" -v "$d/sy_mcp_tool.go:/app/$hook:ro" -e https_proxy -e http_proxy -e GOMAXPROCS=8 -e 'GOPROXY=https://goproxy.io|https://proxy.golang.org|https://goproxy.cn' -v "$d/gomod:/go/pkg/mod" -v "$d/gocache:/root/.cache/go-build" -v "$d/out:/out" -v "$src:/app:ro" -v "$d/rustsrc/third_party/anydoc-go:/app/third_party/anydoc-go:ro" -w /app -e VERSION -e COMMIT_ID="$REVISION" "$goimage" sh -ec 'export GO_VERSION="$(go version)"; make build-prod GO_BUILD_TAGS=anydoc BINARY_NAME=/out/WeKnora'
# Publish only the selected source files. Remove stale paths on upgrades.
for name in scripts config migrations; do
    rm -rf -- "$d/out/$name"
    cp -r "$src/$name" "$d/out/"
done
chmod -R a+rX "$d/out"
