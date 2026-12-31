# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

# ── Frontend: Vite + React ────────────────────────────────────────────────────
# Node 22 LTS matches .nvmrc and CI; Vite 8 requires Node 20.19+ or 22.12+.

# Dev server target used by docker-compose (hot reload).
FROM node:26.15.1-alpine AS dev

WORKDIR /app

# Install dependencies first so this layer is cached until the manifests change.
# package-lock.json is committed, so `npm ci` gives a reproducible install.
COPY package.json package-lock.json ./
RUN npm ci

# Source is bind-mounted over this in docker-compose for hot reload; the COPY
# keeps the image runnable on its own (e.g. `docker run`) without a mount.
COPY . .

EXPOSE 5173

# --host binds to 0.0.0.0 so the port is reachable from outside the container.
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

# Build static assets into /app/dist.
FROM node:26.15.1-alpine AS build

WORKDIR /app

ARG VITE_API_BASE_URL=/lms/api
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Production target: serve dist/ with nginx (SPA fallback + asset caching).
FROM nginx:alpine AS production

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html/lms

EXPOSE 80
