FROM mysql:8.4@sha256:76f0358884cb92d9a086d24e5671c38048d3fef40f2588703d73eb55392d6b69
# Copy into the Linux image so macOS bind-mount execution flags cannot change
# how the official entrypoint sources this initialization script.
COPY --chmod=0644 deploy/mysql/initialize.sh /docker-entrypoint-initdb.d/01-flightwise.sh
