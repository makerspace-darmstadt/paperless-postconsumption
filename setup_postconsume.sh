#!/usr/bin/env bash

# Download Python file from GitLab and store at PAPERLESS_POST_CONSUME_SCRIPT
curl -H "PRIVATE-TOKEN: ${GITLAB_DEPLOY_TOKEN}" -L "$GITLAB_URL" -o "$PAPERLESS_POST_CONSUME_SCRIPT"

# Make the script executable by the paperless user
chmod 755 "$PAPERLESS_POST_CONSUME_SCRIPT"
chown paperless:paperless "$PAPERLESS_POST_CONSUME_SCRIPT" || true
