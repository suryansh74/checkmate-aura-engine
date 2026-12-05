# Build context is services/analyzer (see docker-compose.yml) so we can reach wintrchess/shared
FROM node:22-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends stockfish \
    && ln -sf /usr/games/stockfish /usr/local/bin/stockfish \
    && rm -rf /var/lib/apt/lists/*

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

ENV PORT=3001 STOCKFISH_PATH=/usr/local/bin/stockfish
EXPOSE 3001
CMD ["node", "server.mjs"]
