## 产品介绍

AnGe-Panel 是一款轻量级自托管网站导航与网页收藏面板，支持 Docker 部署，提供网站分组、网页收藏、搜索、主题外观定制、数据备份与浏览器扩展等功能。

## 部署说明

- Docker 镜像：`ghcr.io/liandu2024/ange-panel:v2.53`
- 支持架构：`amd64`、`arm64`
- 容器内部 Web 端口：`3005`
- 数据目录：`/data`（由 1Panel 持久化挂载）
- 通过 1Panel 表单配置宿主机 Web 访问端口

安装完成后访问 `http://服务器IP:设置的端口`。升级应用时请保留数据卷，应用数据存放于 `/data`。v2.53 支持 Docker 用户拉取新镜像后保留 `/data` 无损升级。

上游项目与版本说明：[AnGe-Panel](https://github.com/liandu2024/AnGe-Panel) · [Releases](https://github.com/liandu2024/AnGe-Panel/releases)
