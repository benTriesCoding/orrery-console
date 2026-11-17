# Web image (PLAN 7.2): builds the React app, then serves it with nginx, which also
# passes /api (REST and the live WebSocket) and /docs to the api service.
#
# Build context is the repository root, like the API image (docker-compose.yml).

# --- Stage 1: build the app with the exact versions from package-lock.json ---
FROM node:24.21.0-alpine3.24 AS build

WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Runs the type check and the i18n key check first, like on the laptop.
RUN npm run build

# --- Stage 2: only nginx and the built files ---
FROM nginx:1.30.5-alpine

COPY frontend/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY frontend/nginx/security-headers.conf.template /etc/nginx/orrery/security-headers.conf.template
# nginx runs the executable *.sh files in /docker-entrypoint.d/ before it starts.
COPY frontend/nginx/40-orrery-security-headers.sh /docker-entrypoint.d/
RUN chmod 0755 /docker-entrypoint.d/40-orrery-security-headers.sh
COPY --from=build /src/frontend/dist/ /usr/share/nginx/html/

EXPOSE 80
