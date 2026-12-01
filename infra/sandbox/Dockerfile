# Single-use build/test sandbox for a customer's Angular project.
#
# One image per Node major, because old Angular releases only run on old Node
# (Angular 13/14 need Node 16). Build them with ./build-images.sh.
# The runner (python-analysis/aui_analysis/sandbox/runners.py) starts one
# container per verification job with capabilities dropped, resource limits,
# and the network disconnected after `npm ci --ignore-scripts`.
ARG NODE_IMAGE=node:20-bookworm-slim
FROM ${NODE_IMAGE}

# chromium: headless browser for `ng test`. git: npm dependencies sometimes
# point at git URLs.
RUN apt-get update \
 && apt-get install -y --no-install-recommends chromium git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Chromium refuses to start as root without --no-sandbox. That's acceptable
# here: the container itself is the sandbox. Karma finds the browser through
# CHROME_BIN.
RUN printf '#!/bin/sh\nexec chromium --no-sandbox --disable-dev-shm-usage "$@"\n' \
      > /usr/local/bin/chrome-headless \
 && chmod +x /usr/local/bin/chrome-headless

ENV CHROME_BIN=/usr/local/bin/chrome-headless \
    CI=true \
    NG_CLI_ANALYTICS=false

WORKDIR /app
