FROM node:22-alpine

WORKDIR /app

# Expect the full wintrchess source to be copied in
COPY wintrchess/package*.json ./
COPY wintrchess/client/package*.json ./client/
COPY wintrchess/server/package*.json ./server/
COPY wintrchess/shared/package*.json ./shared/

RUN npm install

COPY wintrchess/ .

RUN npm run build

EXPOSE 8080

CMD ["npm", "start"]
