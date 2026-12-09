# syntax=docker/dockerfile:1
# ---- build ----
FROM node:22-alpine AS build
RUN apk add --no-cache build-base gcc autoconf automake zlib-dev libpng-dev vips-dev git
ENV NODE_ENV=production
WORKDIR /opt/app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build && npm prune --omit=dev

# ---- runtime ----
FROM node:22-alpine
RUN apk add --no-cache vips-dev
ENV NODE_ENV=production \
    STRAPI_TELEMETRY_DISABLED=true
WORKDIR /opt/app
COPY --from=build --chown=node:node /opt/app ./
USER node
EXPOSE 1337
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD wget -q --spider http://127.0.0.1:1337/_health || exit 1
CMD ["npm", "run", "start"]
