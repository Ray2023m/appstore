# MoviePilot Subscription Air Dates

Aggregates the MoviePilot subscription list with each show's next-episode air date (release date for movies) into a single JSON endpoint, so a Homepage subscription card can show capsules like "E05 · airs today". Homepage widget URLs are fixed in services.yaml and cannot be built per subscription, so this service queries each show's schedule server-side and merges the results; new subscriptions are picked up automatically.

## Endpoints

- `GET /subscribe-air`: returns a JSON array; each item has `media_id`, `name`, `type`, `season`, `next_episode`, `next_air_date`, `release_date`. Results are cached for 10 minutes.
- `GET /health`: health check, returns `ok`.

## Install parameters

| Parameter | Description | Default |
| --- | --- | --- |
| Port | Port this service listens on | 8765 |
| MoviePilot URL | LAN address is fine, e.g. `http://10.10.10.10:3000` | `http://10.10.10.10:3000` |
| MoviePilot API Key | Same value as `HOMEPAGE_VAR_MOVIEPILOT_API` in Homepage | required |

The image is built locally from the `app/` directory at install time (`build: ./app`); no pre-published Docker Hub image is needed. The first install needs to pull the `python:3.12-alpine` base image.

## Homepage integration

1. Add environment variable `HOMEPAGE_VAR_MP_AGGREGATOR=<NAS_IP>:8765` to the Homepage container (no `http://` prefix; port must match the install parameter).
2. Point subscription card widget index1 at `http://{{HOMEPAGE_VAR_MP_AGGREGATOR}}/subscribe-air`.
3. Restart the Homepage container and hard-refresh the page.

## Security note

This service has no authentication and its endpoint returns subscription info. Use it on your LAN only and **do not expose the port to the public internet**. The MoviePilot API Key stays in this service's environment variables and is never sent to the browser.
