path "secret/data/crystal/tdm-isolated/tenants/*" {
  capabilities = ["create", "read", "update", "delete"]
}
path "secret/metadata/crystal/tdm-isolated/tenants/*" {
  capabilities = ["delete"]
}
