FROM node:22-alpine
# Everything runs as the unprivileged `node` user, which owns the app folder
# (Vite writes a temporary config file there when it starts).
RUN mkdir /frontend && chown node:node /frontend
WORKDIR /frontend
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY --chown=node:node . .
RUN npm run build
# Static build served with the strict page headers from vite.config.ts.
CMD ["npx", "vite", "preview", "--port", "5173", "--host"]
