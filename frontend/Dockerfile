# syntax=docker/dockerfile:1
# Production image: Next.js standalone output, run as the unprivileged `node` user.
# BACKEND_URL is read when the app is built (the /api rewrite is compiled into the
# server's manifest), so it is a build argument, not a runtime variable.

FROM node:26.14.0-trixie-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
# Lockfile only; no install scripts run.
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM node:26.14.0-trixie-slim AS builder
WORKDIR /app
ARG BACKEND_URL=http://backend:8000
ENV BACKEND_URL=${BACKEND_URL} \
    NEXT_OUTPUT=standalone \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:26.14.0-trixie-slim AS runtime
# Debian security updates on top of the base image (pinned tags are not rebuilt for every
# fix). Set OS_SECURITY_UPDATES=false only where the build cannot reach the Debian mirrors.
ARG OS_SECURITY_UPDATES=true
RUN if [ "$OS_SECURITY_UPDATES" = "true" ]; then         apt-get update         && apt-get upgrade -y --no-install-recommends         && rm -rf /var/lib/apt/lists/*;     fi
# The server needs node only: npm, corepack and yarn (with their own dependency trees,
# which image scanners report) are removed.
RUN rm -rf /usr/local/lib/node_modules /opt/yarn-*     && rm -f /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack         /usr/local/bin/yarn /usr/local/bin/yarnpkg
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/login').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.js"]
