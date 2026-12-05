FROM node:22-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends stockfish && \
    ln -sf /usr/games/stockfish /usr/local/bin/stockfish || true && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json ./
RUN npm install
COPY server.js ./
EXPOSE 3001
CMD ["node", "server.js"]
