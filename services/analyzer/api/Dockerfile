# Build context is services/analyzer (see docker-compose.yml) so we can reach wintrchess/shared
FROM node:22-bookworm-slim

# Stockfish 17.1 from the official release, checked against a pinned SHA-256
# (Debian's apt package is 15.1). Same pins as scripts/get_stockfish.py.
# Old x86-64 CPU without AVX2: build with --build-arg SF_ASSET=stockfish-ubuntu-x86-64
ARG TARGETARCH
ARG SF_ASSET=stockfish-ubuntu-x86-64-avx2
RUN set -eux; \
    apt-get update; apt-get install -y --no-install-recommends ca-certificates curl; \
    if [ "${TARGETARCH:-amd64}" = "amd64" ]; then \
      case "$SF_ASSET" in \
        stockfish-ubuntu-x86-64-avx2) SHA=09e953222dbe80aaea5c33dab265413b295cb8376418445c877708c61e31987d ;; \
        stockfish-ubuntu-x86-64)      SHA=4dafdd04f71e70755a327b5be258937b281e60ba87bc0a5801399908240d4a73 ;; \
        *) echo "unknown SF_ASSET $SF_ASSET"; exit 1 ;; \
      esac; \
      curl -fsSL -o /tmp/sf.tar "https://github.com/official-stockfish/Stockfish/releases/download/sf_17.1/${SF_ASSET}.tar"; \
      echo "$SHA  /tmp/sf.tar" | sha256sum -c -; \
      tar -xf /tmp/sf.tar -C /tmp; install -m 0755 "/tmp/stockfish/${SF_ASSET}" /usr/local/bin/stockfish; \
      rm -rf /tmp/sf.tar /tmp/stockfish; \
    else \
      echo "No official 17.1 Linux build for $TARGETARCH; falling back to Debian stockfish (15.1)"; \
      apt-get install -y --no-install-recommends stockfish; ln -sf /usr/games/stockfish /usr/local/bin/stockfish; \
    fi; \
    apt-get purge -y curl; apt-get autoremove -y; rm -rf /var/lib/apt/lists/*

# 1) Build WintrChess's shared lib (contains the real classify() code)
WORKDIR /app/wintrchess/shared
COPY wintrchess/shared/package*.json ./
# Versions pinned to wintrchess's own package-lock.json (shared/ has no lockfile of its own,
# and newer better-auth releases break its type-check)
RUN npm install --save-exact --no-audit --no-fund \
        better-auth@1.3.4 zod@4.0.10 chess.js@1.4.0 lodash-es@4.17.21 @mliebelt/pgn-parser@1.4.18 \
    && npm install -D --save-exact --no-audit --no-fund \
        typescript@5.8.3 @types/node@20.19.9 @types/lodash-es tsc-alias
COPY wintrchess/shared/ ./
RUN npm run build

# 2) API
WORKDIR /app/api
COPY api/package.json ./
RUN npm install --omit=dev --no-audit --no-fund
COPY api/*.mjs ./

ENV PORT=3001 STOCKFISH_PATH=/usr/local/bin/stockfish SF_THREADS=1 SF_HASH=256 DEFAULT_DEPTH=14
EXPOSE 3001
CMD ["node", "server.mjs"]
