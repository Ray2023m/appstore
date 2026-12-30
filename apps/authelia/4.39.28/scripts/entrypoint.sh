#!/bin/sh
# Authelia 1Panel package entrypoint.
#
# On every start this renders configuration.yml and users_database.yml from
# the 1Panel form environment variables, so form edits (domain, admin
# password, OIDC client) take effect on container recreate. Long-lived
# secrets (JWT/session/storage/HMAC and the OIDC RSA key) are generated once
# into /config/secrets and never overwritten, so upgrades and restarts keep
# existing sessions, TOTP bindings and issued tokens valid.
set -eu
umask 077

CONFIG_DIR="${AUTHELIA_CONFIG_DIR:-/config}"
SECRETS_DIR="${CONFIG_DIR}/secrets"
mkdir -p "${SECRETS_DIR}"

: "${PORTAL_DOMAIN:?PORTAL_DOMAIN is required}"
: "${PORTAL_COOKIE_DOMAIN:?PORTAL_COOKIE_DOMAIN is required}"
: "${PORTAL_ADMIN_USER:?PORTAL_ADMIN_USER is required}"
: "${PORTAL_ADMIN_PASSWORD:?PORTAL_ADMIN_PASSWORD is required}"
: "${PORTAL_ADMIN_EMAIL:?PORTAL_ADMIN_EMAIL is required}"
: "${PORTAL_OIDC_REDIRECT_URI:?PORTAL_OIDC_REDIRECT_URI is required}"
: "${PORTAL_OIDC_CLIENT_ID:?PORTAL_OIDC_CLIENT_ID is required}"
: "${PORTAL_OIDC_CLIENT_SECRET:?PORTAL_OIDC_CLIENT_SECRET is required}"

# Escape a value for a YAML single-quoted scalar.
yaml_escape() {
  printf '%s' "$1" | sed "s/'/''/g"
}

gen_secret() {
  file="$1"
  if [ ! -s "${file}" ]; then
    tr -dc 'A-Za-z0-9' </dev/urandom | head -c 64 >"${file}.tmp"
    mv "${file}.tmp" "${file}"
  fi
  chmod 600 "${file}"
  cat "${file}"
}

JWT_SECRET="$(gen_secret "${SECRETS_DIR}/jwt_secret")"
SESSION_SECRET="$(gen_secret "${SECRETS_DIR}/session_secret")"
STORAGE_KEY="$(gen_secret "${SECRETS_DIR}/storage_encryption_key")"
HMAC_SECRET="$(gen_secret "${SECRETS_DIR}/oidc_hmac_secret")"

if [ ! -s "${SECRETS_DIR}/private.pem" ]; then
  authelia crypto pair rsa generate --directory "${SECRETS_DIR}" --bits 2048 >/dev/null
fi
chmod 600 "${SECRETS_DIR}/private.pem"
# Indent the PEM for the YAML block scalar below.
OIDC_KEY="$(sed 's/^/            /' "${SECRETS_DIR}/private.pem")"

ADMIN_HASH="$(authelia crypto hash generate argon2 --password "${PORTAL_ADMIN_PASSWORD}" | sed -n 's/^Digest: //p')"
CLIENT_HASH="$(authelia crypto hash generate pbkdf2 --password "${PORTAL_OIDC_CLIENT_SECRET}" | sed -n 's/^Digest: //p')"
[ -n "${ADMIN_HASH}" ] || { echo "failed to hash admin password" >&2; exit 1; }
[ -n "${CLIENT_HASH}" ] || { echo "failed to hash OIDC client secret" >&2; exit 1; }

cat >"${CONFIG_DIR}/configuration.yml.tmp" <<EOF
---
theme: 'dark'
default_2fa_method: 'totp'

server:
  address: 'tcp://:9091'

log:
  level: 'info'

totp:
  issuer: '$(yaml_escape "${PORTAL_COOKIE_DOMAIN}")'

webauthn:
  display_name: 'Atrium'

identity_validation:
  reset_password:
    jwt_secret: '${JWT_SECRET}'

authentication_backend:
  file:
    path: '${CONFIG_DIR}/users_database.yml'

access_control:
  default_policy: 'two_factor'

session:
  secret: '${SESSION_SECRET}'
  cookies:
    - name: 'authelia_session'
      domain: '$(yaml_escape "${PORTAL_COOKIE_DOMAIN}")'
      authelia_url: 'https://$(yaml_escape "${PORTAL_DOMAIN}")'
      expiration: '1 day'
      inactivity: '2 hours'
      remember_me: '1 month'

regulation:
  max_retries: 3
  find_time: '2 minutes'
  ban_time: '5 minutes'

storage:
  encryption_key: '${STORAGE_KEY}'
  local:
    path: '${CONFIG_DIR}/db.sqlite3'

notifier:
  filesystem:
    filename: '${CONFIG_DIR}/notification.txt'

identity_providers:
  oidc:
    hmac_secret: '${HMAC_SECRET}'
    jwks:
      - key_id: 'main'
        algorithm: 'RS256'
        use: 'sig'
        key: |
${OIDC_KEY}
    clients:
      - client_id: '$(yaml_escape "${PORTAL_OIDC_CLIENT_ID}")'
        client_name: 'Atrium'
        client_secret: '${CLIENT_HASH}'
        public: false
        redirect_uris:
          - '$(yaml_escape "${PORTAL_OIDC_REDIRECT_URI}")'
        scopes:
          - 'openid'
          - 'profile'
          - 'email'
          - 'groups'
        grant_types:
          - 'authorization_code'
        response_types:
          - 'code'
        authorization_policy: 'two_factor'
        consent_mode: 'pre-configured'
        pre_configured_consent_duration: '1 year'
        token_endpoint_auth_method: 'client_secret_basic'
EOF
mv "${CONFIG_DIR}/configuration.yml.tmp" "${CONFIG_DIR}/configuration.yml"
chmod 600 "${CONFIG_DIR}/configuration.yml"

cat >"${CONFIG_DIR}/users_database.yml.tmp" <<EOF
---
users:
  $(yaml_escape "${PORTAL_ADMIN_USER}"):
    disabled: false
    displayname: '$(yaml_escape "${PORTAL_ADMIN_USER}")'
    password: '${ADMIN_HASH}'
    email: '$(yaml_escape "${PORTAL_ADMIN_EMAIL}")'
    groups:
      - 'admins'
EOF
mv "${CONFIG_DIR}/users_database.yml.tmp" "${CONFIG_DIR}/users_database.yml"
chmod 600 "${CONFIG_DIR}/users_database.yml"

# Hand over to the image's own entrypoint (PUID/PGID handling), falling back
# to the binary directly when it is not present.
if [ -x /app/entrypoint.sh ]; then
  exec /app/entrypoint.sh --config "${CONFIG_DIR}/configuration.yml"
else
  exec authelia --config "${CONFIG_DIR}/configuration.yml"
fi
