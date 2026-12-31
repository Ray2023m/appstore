# Glance

Self-hosted dashboard that puts all your feeds in one place, configured entirely through YAML files.

## Difference from the official package

The official 1Panel package mounts only a single `data/glance.yml` file with no assets directory, so setting `assets-path` fails with `assets directory does not exist`, custom CSS has nowhere to live, and split config files (`$include`) do not work.

This package mounts whole directories under the app directory's `data/`, preserved across updates:

- `data/config/` → container `/app/config`, main config `glance.yml`, split files via `$include` supported
- `data/assets/` → container `/app/assets`, custom CSS, icons and logos, served under `/assets/`

The default config already sets `server.assets-path: /app/assets` and `theme.custom-css-file: /assets/user.css`; edit `data/assets/user.css` to add your own styles.

## Usage

Set the web port during installation, then open `http://server-ip:8080`.

Edit `data/config/glance.yml` in the app directory; changes reload automatically without restarting the container. See the [official documentation](https://github.com/glanceapp/glance/blob/main/docs/configuration.md) for configuration options.

## Migrating from the official package

1. Back up `data/glance.yml` from the old app directory
2. Uninstall the official package and install this one with the same port
3. Copy the backed-up `glance.yml` to `data/config/glance.yml` in the new app directory
4. Put custom CSS files into `data/assets/` and make sure `custom-css-file` in `glance.yml` points to the right file name
5. Restart the container; the assets error should be gone
