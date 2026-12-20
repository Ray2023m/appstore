# hub 聚合

家里数据聚合服务：把各数据源聚合成简单 JSON 接口，供 Homepage customapi widget 读取。按模块分路由，以后接入更多数据源时加模块即可。

## 接口

- `GET /openresty/stats`：OpenResty 网站统计，经 1Panel 面板 API `POST /api/v2/websites/search` 获取（HMAC-SHA256 签名）。返回 `{"total":26,"running":26,"ssl_days":89,"ssl_expire":"2027-03-20"}`，缓存 5 分钟。上游失败返回 502 与错误信息。
- `GET /ugreen/stats`：绿联 NAS 状态。官方访问令牌 OpenCLI 接口（`POST /ugreen/opencli/v1/ugreen.taskmgr.internal.grpc/taskserv.TaskManage/GetRunOverview`，Bearer 令牌 + protobuf），RunOverview 字段全解析（字段表来源 BuvkB/dsh-ugreen-nas catalog.json，该消息无运行时长字段）。返回字段：`cpu`/`cpu_temp`/`mem`/`disk_status`（原有，硬盘状态取 disks 中最严重一块：正常/警告/危险/故障，异常带盘名）、`gpu`、`mem_used`/`mem_total`、`fan_speed`（最高转速）/`fan_count`/`fans[]`、`net_send_rate`/`net_recv_rate`（各网卡求和）/`nets[]`（name/send_rate/recv_rate）、`disk_count`/`disk_temp_max`/`disk_used_percent_max`/`disk_read_rate`/`disk_write_rate`/`disks[]`（每块盘 name/status/status_code/type/type_code/size/temperature/used_percent/read_rate/write_rate）、`volume_read_rate`/`volume_write_rate`。容量与速率原样返回，推定字节与字节/秒。
  - 令牌开通：桌面端「绿联云」客户端 → 个人中心 → 本地账号 → 访问与授权 → 访问令牌 → 创建（网页控制面板无此入口），只勾**任务监控**（及需要的存储）只读权限；令牌只显示一次，权限建后不可改，缺权限需重建。
- `GET /ikuai/stats`：iKuai 状态。用官方个人 API 令牌（OpenAPI v4，Bearer）调 `/api/v4.0/monitoring/system`。
  - 令牌开通：iKuai 4.0 路由器后台 → 系统设置 → 个人令牌（或账户设置/爱快云 → 新建 API 令牌），只显示一次，创建后立刻复制。返回 `{"cpu":..,"mem":..,"online_devices":..,"connect_num":..,"upload_speed":..,"download_speed":..,"uptime":"x天x小时"}`。
- `GET /health`：健康检查，返回 `ok`。

## 安装参数

| 参数 | 说明 | 默认 |
| --- | --- | --- |
| 端口 | 本服务对外端口 | 8766 |
| 1Panel 面板地址 | 面板内网地址 | `http://127.0.0.1:8080` |
| 1Panel API Key | 面板 API 接口密钥 | 必填 |
| 绿联 NAS 地址 | NAS 管理地址，必须改成自己的 `https://<NAS 局域网 IP>:9443`，不要填域名/反代地址（容器内 DNS 可能解析到 fake-ip 导致超时），不要保留示例地址；裸 IP 会自动补 `https://…:9443` | 示例 `https://192.168.1.10:9443` |
| 绿联访问令牌 | 官方 OpenCLI 访问令牌（开通见上） | 绿联卡必填 |
| iKuai 地址 | 路由器管理地址 | 默认 `http://192.168.1.1` |
| iKuai API 令牌 | 4.0 官方个人 API 令牌（开通见上） | iKuai 卡必填 |

镜像在安装时由本地 `app/` 目录构建（`build: ./app`），无需预先发布到 Docker Hub；首次安装需要能拉取 `python:3.12-alpine` 基础镜像。

## Homepage 接入

OpenResty/绿联/iKuai 三张卡 widget 分别指向 hub 的 `/openresty/stats`、`/ugreen/stats`、`/ikuai/stats`，如 OpenResty 卡指向 `http://{{HOMEPAGE_VAR_DOCKER_HOST}}:8766/openresty/stats`（v185 services.yaml 已配好），无需新增 Homepage 环境变量。

## 安全提示

本服务自身无鉴权，只在局域网内使用，**不要把端口映射到公网**；API Key 只存在于本服务环境变量中，不会下发到浏览器。

1Panel API Key 开通：面板左下角用户菜单 → 用户信息 →「API 接口」启用 →「详情」维护 API Key、IP 白名单和有效时间。IP 白名单填 hub 所在网段（如 `192.168.1.0/24`），或全放行 `0.0.0.0/0` + `::/0`（不推荐公网暴露时使用）。
