#!/bin/bash
# The official entrypoint sources this file. Keep strict options and variables
# inside a subshell so they cannot change the remainder of its startup flow.
(
set -euo pipefail
# Generate hex-only database passwords with scripts/configure_local.py.
for key in PROFILE_DB_PASSWORD DATASET_DB_PASSWORD ANALYTICS_DB_PASSWORD; do
  value="${!key}"
  if [[ ! "$value" =~ ^[a-f0-9]{32,128}$ ]]; then
    echo "Database passwords must be generated hex strings" >&2
    exit 1
  fi
done
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --protocol=socket -uroot <<SQL
CREATE DATABASE IF NOT EXISTS profile_db CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS dataset_db CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS analytics_db CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS 'profile'@'%' IDENTIFIED BY '$PROFILE_DB_PASSWORD';
CREATE USER IF NOT EXISTS 'dataset'@'%' IDENTIFIED BY '$DATASET_DB_PASSWORD';
CREATE USER IF NOT EXISTS 'analytics'@'%' IDENTIFIED BY '$ANALYTICS_DB_PASSWORD';
GRANT ALL PRIVILEGES ON profile_db.* TO 'profile'@'%';
GRANT ALL PRIVILEGES ON dataset_db.* TO 'dataset'@'%';
GRANT ALL PRIVILEGES ON analytics_db.* TO 'analytics'@'%';
SQL
)
