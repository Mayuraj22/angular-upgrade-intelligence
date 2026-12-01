#!/bin/sh
# Build one sandbox image per Node major the runner can ask for
# (see sandbox_image() in python-analysis/aui_analysis/sandbox/runners.py).
# Usage: ./build-images.sh            build all
#        ./build-images.sh 18         build only aui-sandbox:node18
set -e
cd "$(dirname "$0")"

build() {
  docker build -t "aui-sandbox:node$1" --build-arg "NODE_IMAGE=$2" .
}

case "${1:-all}" in
  16)  build 16 node:16-bullseye-slim ;;
  18)  build 18 node:18-bookworm-slim ;;
  20)  build 20 node:20-bookworm-slim ;;
  22)  build 22 node:22-bookworm-slim ;;
  all)
    build 16 node:16-bullseye-slim
    build 18 node:18-bookworm-slim
    build 20 node:20-bookworm-slim
    build 22 node:22-bookworm-slim
    ;;
  *) echo "unknown node version: $1" >&2; exit 1 ;;
esac
