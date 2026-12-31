#!/bin/sh
# Копируются только подготовленные материалы этого стенда в его именованные тома.
set -eu
for service in core tenant vault storage; do
  target="/out/$service"
  mkdir -p "$target"
  cp "/source/tls/$service/server.crt" "$target/server.crt"
  cp "/source/tls/$service/server.key" "$target/server.key"
  cp /source/ca.crt "$target/ca.crt"
  chmod 600 "$target/server.key"
  chmod 644 "$target/server.crt" "$target/ca.crt"
done
cp /out/storage/server.crt /out/storage/rustfs_cert.pem
cp /out/storage/server.key /out/storage/rustfs_key.pem
chown -R 999:999 /out/core /out/tenant
chown -R 100:1000 /out/vault
chown -R 10001:10001 /out/storage
mkdir -p /out/vault-data /out/storage-data
chown 100:1000 /out/vault-data
chown 10001:10001 /out/storage-data
mkdir -p /out/trust
cp /source/ca.crt /out/trust/root.crt
chmod 755 /out/trust
chmod 644 /out/trust/root.crt
for service in api worker storage; do
  target="/identity/$service"
  mkdir -p "$target"
  if [ -f "/source/identity/$service/vault.token" ]; then
    cp "/source/identity/$service/vault.token" "$target/vault.token"
    chmod 600 "$target/vault.token"
  fi
  if [ "$service" = storage ]; then
    cp /source/secrets/storage-root-access "$target/access.key"
    cp /source/secrets/storage-root-secret "$target/secret.key"
    chmod 600 "$target/access.key" "$target/secret.key"
    chown -R 10001:10001 "$target"
  else
    chown -R 10002:10002 "$target"
  fi
done
