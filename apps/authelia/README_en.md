# Authelia

Self-hosted single sign-on and two-factor portal with OpenID Connect (OIDC). This package pre-configures an OIDC client named Atrium for Homepage sign-in.

## Introduction

Authelia is an open-source authentication and authorization server: one account plus a second factor (TOTP or WebAuthn passkeys) protects multiple home services. There is no sign-up; the user list is fully administrator-controlled.

## Install form

| Field | Notes |
| --- | --- |
| Port | Host port mapped to container port 9091; point your reverse proxy here |
| Authelia Domain | Host used to reach Authelia, port allowed, no scheme, e.g. `auth.example.com` or `auth.example.com:9443` |
| Cookie Domain | Root domain, e.g. `example.com`; Authelia and protected apps must share it |
| Admin Username / Password / Email | The single administrator account |
| Homepage OIDC Redirect URI | Full URL: `https://<homepage host>/api/auth/callback/homepage-oidc`, including the port the browser actually uses |
| OIDC Client ID | Defaults to `atrium`; keep Homepage in sync |
| OIDC Client Secret | Generate randomly at install; put the same value into Homepage |

## After installing

1. **Reverse proxy**: create an HTTPS site for the Authelia domain pointing at the install port. Cookies are Secure, so HTTPS is required; forward `Host`, `X-Forwarded-Proto` and `X-Forwarded-For`.
2. **Enroll two-factor**: open `https://<authelia domain>`, sign in as admin and bind TOTP or a passkey. The bundled OIDC client requires two factors (`authorization_policy: two_factor`); change it to `one_factor` in `configuration.yml` if you really do not want 2FA (note: form changes regenerate the config on container recreate and overwrite manual edits).
3. **Enable OIDC in Homepage**: add these environment variables and recreate the Homepage container:

   ```text
   HOMEPAGE_AUTH_ENABLED=true
   HOMEPAGE_AUTH_SECRET=<random string, at least 32 chars>
   HOMEPAGE_EXTERNAL_URL=https://<homepage host>
   HOMEPAGE_OIDC_ISSUER=https://<authelia domain>
   HOMEPAGE_OIDC_CLIENT_ID=atrium
   HOMEPAGE_OIDC_CLIENT_SECRET=<the client secret from the form>
   HOMEPAGE_OIDC_NAME=Authelia
   ```

   The issuer is the Authelia address with no path. The redirect URI must match the form value character for character.

## How configuration is generated

On every start the entrypoint renders `configuration.yml` and `users_database.yml` from the form environment variables, so form edits take effect on container recreate. Long-lived secrets and the OIDC RSA key are generated once into `secrets/` in the data directory and never overwritten.

## Changing the password

Edit the admin password in the 1Panel form and recreate the container. The OIDC client secret works the same way; remember to sync Homepage.

## Data and backups

The data directory holds `configuration.yml`, `users_database.yml`, `db.sqlite3` (2FA enrollments, sessions, OIDC grants) and `secrets/` (mode 600). Back up the whole directory; losing `secrets/` invalidates enrolled second factors and issued tokens.

## Upgrades

Back up first. The version directory matches the image tag (4.39.28); do not switch to latest. Sessions are in memory, so a container restart requires signing in again.

## Links

- Website: https://www.authelia.com/
- Source: https://github.com/authelia/authelia
- OIDC clients docs: https://www.authelia.com/configuration/identity-providers/openid-connect/clients/
