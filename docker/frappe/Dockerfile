# Base supplies Bench, dependency trees, toolchain and process launchers only.
ARG FRAPPE_BASE
FROM ${FRAPPE_BASE}
ARG FRAPPE_REV
WORKDIR /home/frappe/frappe-bench
COPY --chown=frappe:root . apps/frappe-build/
RUN set -eu; \
    for f in package.json yarn.lock pyproject.toml; do cmp "apps/frappe/$f" "apps/frappe-build/$f"; done; \
    for dir in . flow flow/harness/ui/core studio/frontend island-toolchain ui; do \
      if [ -d "apps/frappe/$dir/node_modules" ]; then mv "apps/frappe/$dir/node_modules" "apps/frappe-build/$dir/"; fi; \
    done; \
    rm -rf apps/frappe apps/erpnext assets/erpnext; \
    mv apps/frappe-build apps/frappe; \
    printf 'frappe\n' > sites/apps.txt; \
    rm -rf sites/assets; ln -s "$PWD/assets" sites/assets; \
    rm -f assets/assets.json assets/assets-rtl.json; \
    env/bin/python -c "import frappe;print('Frappe source', frappe.__version__)"; \
    printf '%s' '{"socketio_port":9000,"webserver_port":8000}' > sites/common_site_config.json; \
    bench build --app frappe --production --force; \
    test -s assets/assets.json; test -d apps/frappe/frappe/public/dist/js
LABEL org.opencontainers.image.revision=${FRAPPE_REV} io.senyuan.build=source
