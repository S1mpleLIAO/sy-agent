FROM m.daocloud.io/docker.io/library/node:24-bookworm AS builder
WORKDIR /frontend
ENV VITE_IS_DOCKER=true NODE_OPTIONS=--max-old-space-size=6144
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund --fetch-retries=3
COPY . .
ARG REVISION
ENV VITE_FRONTEND_COMMIT=$REVISION VITE_BASE_PATH=/
RUN npm run build
FROM m.daocloud.io/docker.io/wechatopenai/weknora-ui@sha256:f8da2f2fa71c283ed79288886ffeabc9c2cd913cba4f412003c57c6d75978b69
RUN rm -rf /usr/share/nginx/html/*
COPY --from=builder /frontend/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY nginx-api-proxy.conf /etc/nginx/api-proxy.conf
COPY nginx-http.conf /etc/nginx/conf.d/00-weknora-http.conf
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh
ARG REVISION
LABEL org.opencontainers.image.revision=$REVISION
