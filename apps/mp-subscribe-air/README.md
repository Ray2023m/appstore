# MoviePilot 订阅播出日期

把 MoviePilot 订阅列表与每部剧下一集的播出日期（电影为上映日期）聚合为一个 JSON 接口，供 Homepage 订阅卡显示「E05 · 今天播出」这类胶囊。Homepage 的 widget 地址写死在 services.yaml、无法按订阅动态拼接，本服务在服务端逐部查询排期后合并返回，新订阅自动跟上。

## 接口

- `GET /subscribe-air`：返回 JSON 数组，每项含 `media_id`、`name`、`type`、`season`、`next_episode`、`next_air_date`、`release_date`。结果缓存 10 分钟。
- `GET /health`：健康检查，返回 `ok`。

## 安装参数

| 参数 | 说明 | 默认 |
| --- | --- | --- |
| 端口 | 本服务对外端口 | 8765 |
| MoviePilot 地址 | 局域网地址即可，如 `http://10.10.10.10:3000` | `http://10.10.10.10:3000` |
| MoviePilot API Key | 与 Homepage 里 `HOMEPAGE_VAR_MOVIEPILOT_API` 同一个值 | 必填 |

镜像在安装时由本地 `app/` 目录构建（`build: ./app`），无需预先发布到 Docker Hub；首次安装需要能拉取 `python:3.12-alpine` 基础镜像。

## Homepage 接入

1. Homepage 容器加环境变量 `HOMEPAGE_VAR_MP_AGGREGATOR=<NAS_IP>:8765`（不带 `http://`，端口与安装时填写的一致）。
2. 订阅卡 widget index1 指向 `http://{{HOMEPAGE_VAR_MP_AGGREGATOR}}/subscribe-air`（v24 的 services-subscribe.yaml 已配好）。
3. 重启 Homepage 容器并强刷页面。

## 安全提示

本服务自身无鉴权，接口会返回订阅信息。只在局域网内使用，**不要把端口映射到公网**；MoviePilot API Key 只存在于本服务环境变量中，不会下发到浏览器。
