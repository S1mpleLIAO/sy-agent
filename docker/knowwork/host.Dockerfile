ARG BASE
FROM ${BASE}
USER root
RUN rm -rf /app/plugins /app/profile
COPY app/ /app/
COPY entrypoint.sh /usr/local/bin/knowwork-host-entrypoint
USER node
