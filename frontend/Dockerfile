# syntax=docker/dockerfile:1
# Front Kinapp : build Vite (PWA) puis fichiers statiques servis par Caddy, qui relaie
# aussi /api, /admin et /static vers l'API. Rien de Node dans l'image finale.
ARG NODE_IMAGE=node:22-alpine
ARG CADDY_IMAGE=caddy:2.10-alpine

FROM ${NODE_IMAGE} AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM ${CADDY_IMAGE}
COPY --from=build /app/dist /srv
COPY Caddyfile /etc/caddy/Caddyfile
RUN caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
EXPOSE 80 443
# L'API d'admin de Caddy (localhost:2019, interne au conteneur) répond tant que Caddy tourne.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:2019/config/ || exit 1
