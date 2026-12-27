#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
src=${WK_SOURCE:-$PWD/frameworks/weknora}
d=$PWD/runtime/weknora/build
mkdir -p "$d"/{gomod,gocache,out,cargo,rustsrc/third_party}
goimage=$WK_BUILDER
rustimage=m.daocloud.io/docker.io/library/rust:bookworm@sha256:ee8a3230f0354f37138a93947f3e75893448215e160623e125340aa2da114b1d
if [[ ! -s "$d/rustsrc/third_party/anydoc-go/lib/linux_amd64_gnu/libanydoc_go.a" || "$(cat "$d/rustsrc/version" 2>/dev/null)" != "$REVISION" ]]; then
  if [[ ${1:-} == --test-im ]]; then echo "Build the pinned WeKnora image first" >&2; exit 1; fi
  cp -r "$src/third_party/anydoc-go" "$d/rustsrc/third_party/"
  cp -r "$src/scripts" "$d/rustsrc/"
  docker run --rm --network host -e https_proxy -e http_proxy -e CARGO_BUILD_JOBS=8 -e CARGO_NET_RETRY=4 -v "$d/cargo:/usr/local/cargo/registry" -v "$d/rustsrc:/app" -w /app "$rustimage" bash scripts/build-anydoc-lib.sh
  echo "$REVISION" > "$d/rustsrc/version"
fi
# A nested read-only bind masks only internal/im, leaving the official tree intact.
stage=$(mktemp -d "$d/overlay.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
case "${1:-}" in
  --plugin) target=worker ;;
  --test-im) target=test ;;
  "") target=app ;;
  *) echo "Unknown build mode" >&2; exit 2 ;;
esac
python3 -B scripts/im_overlay.py "$src/internal/im" "$stage/im" "$REVISION" "$target"
hook=internal/agent/tools/mcp_tool.go
qa=internal/handler/session/qa.go
python3 docker/weknora/with_session.py "$src/$hook" "$stage/sy_mcp_tool.go" "$src/$qa" "$stage/sy_qa.go"
mounts=(
  -v "$src:/app:ro"
  -v "$stage/im:/app/internal/im:ro"
  -v "$stage/sy_qa.go:/app/$qa:ro" -v "$stage/sy_mcp_tool.go:/app/$hook:ro"
  -v "$d/rustsrc/third_party/anydoc-go:/app/third_party/anydoc-go:ro"
  -v "$d/gomod:/go/pkg/mod" -v "$d/gocache:/root/.cache/go-build"
  -e GOMAXPROCS=8 -w /app
)
if [[ "$target" == worker ]]; then
  : "${IM_OUTPUT:?missing private plugin build directory}"
  docker run --rm --network host "${mounts[@]}" -e https_proxy -e http_proxy \
    -e 'GOPROXY=https://goproxy.io|https://proxy.golang.org|https://goproxy.cn' \
    -v "$IM_OUTPUT:/out" "$goimage" go build -buildvcs=false -tags anydoc \
    -ldflags="-s -w" -o /out/dingtalk ./internal/im/syworker
  exit 0
fi
if [[ "$target" == test ]]; then
  # No network, secrets, user uploads or production job directory in these tests.
  docker run --rm --network none "${mounts[@]}" \
    --tmpfs /attendance:rw,nosuid,nodev,noexec,size=8m,mode=1777 \
    -e SY_IM_TEST_ATTENDANCE_TMPFS=1 -e GOPROXY=off "$goimage" \
    go test -v -count=1 -tags anydoc ./internal/im/...
  exit 0
fi
docker run --rm --network host "${mounts[@]}" -e https_proxy -e http_proxy \
  -e 'GOPROXY=https://goproxy.io|https://proxy.golang.org|https://goproxy.cn' \
  -v "$d/out:/out" -e VERSION -e COMMIT_ID="$REVISION" "$goimage" \
  sh -ec 'export GO_VERSION="$(go version)"; make build-prod GO_BUILD_TAGS=anydoc BINARY_NAME=/out/WeKnora'
# Publish only the selected source files. Remove stale paths on upgrades.
for name in scripts config migrations; do
    rm -rf -- "$d/out/$name"
    cp -r "$src/$name" "$d/out/"
done
chmod -R a+rX "$d/out"
