path "p4-transit/keys" {
  capabilities = ["list"]
}
path "p4-transit/keys/*" {
  capabilities = ["create", "read", "update", "delete", "list"]
}
path "p4-transit/encrypt/*" {
  capabilities = ["create", "update"]
}
path "p4-transit/decrypt/*" {
  capabilities = ["create", "update"]
}
path "p4-transit/rewrap/*" {
  capabilities = ["create", "update"]
}
path "p4-kms-meta/data/rustfs/kms/keys/*" {
  capabilities = ["create", "update", "read"]
}
path "p4-kms-meta/metadata/rustfs/kms/keys/*" {
  capabilities = ["read", "list", "delete"]
}
