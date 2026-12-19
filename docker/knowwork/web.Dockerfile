ARG BASE
FROM ${BASE}
USER root
RUN rm -rf /usr/share/nginx/html
COPY dist/ /usr/share/nginx/html/
USER 101
