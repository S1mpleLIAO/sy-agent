ARG BASE
FROM ${BASE}
# Keep Python dependencies and package metadata. Replace the entire module tree.
USER root
RUN rm -rf /opt/venv/lib/python3.12/site-packages/knowwork_server
COPY python/ /opt/venv/lib/python3.12/site-packages/
COPY extension/ /opt/sy-ext/
USER 10001
ENV PYTHONDONTWRITEBYTECODE=1
