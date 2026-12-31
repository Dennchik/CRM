#!/bin/sh
# Выполняется образом PostgreSQL только при первом запуске нового тома.
set -eu
psql --set=ON_ERROR_STOP=1 --username postgres --dbname crystal_core_tdm_isolated \
  --set=api_password="$(cat /run/p4/core-api)" \
  --set=worker_password="$(cat /run/p4/core-worker)" \
  --set=migrator_password="$(cat /run/p4/core-migrator)" <<'SQL'
CREATE ROLE crystal_p4_api LOGIN PASSWORD :'api_password';
CREATE ROLE crystal_p4_worker LOGIN PASSWORD :'worker_password';
CREATE ROLE crystal_p4_migrator LOGIN PASSWORD :'migrator_password';
ALTER DATABASE crystal_core_tdm_isolated OWNER TO crystal_p4_migrator;
ALTER SCHEMA public OWNER TO crystal_p4_migrator;
GRANT CONNECT ON DATABASE crystal_core_tdm_isolated TO crystal_p4_api, crystal_p4_worker;
GRANT USAGE ON SCHEMA public TO crystal_p4_api, crystal_p4_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE crystal_p4_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO crystal_p4_api, crystal_p4_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE crystal_p4_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO crystal_p4_api, crystal_p4_worker;
SQL
