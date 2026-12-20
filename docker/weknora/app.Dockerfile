FROM m.daocloud.io/docker.io/wechatopenai/weknora-app@sha256:66f26e5349b41acb7c683c32c3bd066121b6b931008b66c2f92304f51d84b426
WORKDIR /app
COPY WeKnora /app/WeKnora
COPY scripts/ /app/scripts/
COPY config/ /app/config/
COPY migrations/ /app/migrations/
RUN chmod -R a+rX /app/config /app/scripts /app/migrations && chmod +x /app/scripts/*.sh /app/WeKnora
ARG REVISION
LABEL org.opencontainers.image.revision=$REVISION
