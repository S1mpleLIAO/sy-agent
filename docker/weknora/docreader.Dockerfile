FROM m.daocloud.io/docker.io/wechatopenai/weknora-docreader@sha256:809d0201da937f8f5acc5fc8d7a3b5aec5b0eaab2ddae76b53f71dd140e08b88
WORKDIR /app
RUN rm -rf /app/docreader
COPY docreader/ /app/docreader/
RUN /app/.venv/bin/python -c 'import docreader.container_entrypoint,docreader.proto.docreader_pb2_grpc'
ARG REVISION
LABEL org.opencontainers.image.revision=$REVISION
