# Builds the frontend and serves it with Caddy, which also proxies /api to the backend.
FROM node:24-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM caddy:2-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY deploy/locked.html /etc/caddy/locked/index.html
COPY --from=build /app/dist /srv
