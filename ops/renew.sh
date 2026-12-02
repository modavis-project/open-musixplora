#!/bin/sh
# Reuse NPM's existing ACME account and webroot for this certificate only.
set -eu
docker exec npm-app-1 /opt/certbot/bin/certbot renew --quiet --cert-name open-musixplora \
    --deploy-hook 'nginx -t -q && nginx -s reload'
