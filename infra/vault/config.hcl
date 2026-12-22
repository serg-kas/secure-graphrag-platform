# Persistent Vault config (NOT used in dev mode).
# To switch from dev → file backend:
#   1. Replace `command: server -dev` with `command: server`
#      and mount this file to /vault/config/config.hcl
#   2. Remove VAULT_DEV_* env vars
#   3. Use `vault operator init` / `vault operator unseal`

storage "file" {
  path = "/vault/data"
}

listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = "true"   # MVP; in production use TLS
}

api_addr = "http://vault:8200"
disable_mlock = true
ui = true
