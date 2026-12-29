FROM node:24-bookworm-slim AS base
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends openssl ca-certificates && rm -rf /var/lib/apt/lists/*
FROM base AS build
COPY package*.json ./
COPY prisma ./prisma
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY tsconfig.json ./
COPY src ./src
COPY vendor ./vendor
RUN npm run build
FROM build AS migrate
USER node
CMD ["node","node_modules/prisma/build/index.js","migrate","deploy"]
FROM build AS production
RUN npm prune --omit=dev --ignore-scripts --no-audit --no-fund
FROM base
ENV NODE_ENV=production
COPY --from=production /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist
COPY --from=build /app/vendor ./vendor
USER node
CMD ["node","dist/main.js"]
