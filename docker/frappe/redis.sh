#!/bin/sh
set -eu
redis-server --appendonly yes &
queue=$!
redis-server --port 6380 --dir /tmp --save '' --maxmemory 256mb --maxmemory-policy allkeys-lru &
cache=$!
finish() {
    trap - TERM INT
    kill -TERM "$queue" "$cache" 2>/dev/null || :
    wait "$queue" || :
    wait "$cache" || :
}
trap 'finish; exit 0' TERM INT
wait -n || :
finish
exit 1
