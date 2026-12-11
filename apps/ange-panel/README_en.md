## Introduction

AnGe-Panel is a lightweight, self-hosted website navigation and bookmark panel. It supports Docker deployment and includes grouped website links, web bookmarks, search, appearance customization, data backup, and a browser extension.

## Deployment

- Docker image: `ghcr.io/liandu2024/ange-panel:v2.52`
- Supported architectures: `amd64`, `arm64`
- Internal Web port: `3005`
- Data directory: `/data` (persistently mounted by 1Panel)
- Configure the host Web access port in the 1Panel form.

After installation, visit `http://SERVER_IP:YOUR_PORT`. Keep the data volume when upgrading; application data is stored in `/data`.

Upstream project and releases: [AnGe-Panel](https://github.com/liandu2024/AnGe-Panel) · [Releases](https://github.com/liandu2024/AnGe-Panel/releases)
