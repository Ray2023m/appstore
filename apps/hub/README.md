# hub 聚合

家里数据聚合服务：把各数据源聚合成简单 JSON 接口，供 Homepage customapi widget 读取。按模块分路由，以后接入更多数据源时加模块即可。

## 接口

- `GET /openresty/stats`：OpenResty 网站统计，经 1Panel 面板 API `POST /api/v2/websites/search` 获取（HMAC-SHA256 签名）。返回 `{"total":26,"running":26,"ssl_days":89,"ssl_expire":"2027-03-20"}`，缓存 5 分钟。上游失败返回 502 与错误信息。
- `GET /panel/stats`：1Panel 概览。面板 API `GET /api/v2/dashboard/base/all/all`（官方 mcp-1panel get_dashboard_info 同接口）+ 网站证书。返回 hostname/os/cpu_cores/cpu_logical_cores/cpu_model/cpu/mem/mem_used/mem_total/mem_available/swap/swap_used/swap_total/disk/disk_used/disk_total/disk_free/disks[]/load1/5/15/load_percent/procs/uptime/uptime_days/uptime_text/net_sent/net_recv/websites/websites_running/apps/databases/cronjobs/ssl_days/ssl_expire。复用 1Panel 面板地址与 API Key，无新增参数。缓存 30 秒。`GET /proxmox/raw` 透传节点状态原始 JSON（脱敏，调试传感器字段格式用）。
- `GET /ugreen/stats`：绿联 NAS 状态。官方访问令牌 OpenCLI 接口（`POST /ugreen/opencli/v1/ugreen.taskmgr.internal.grpc/taskserv.TaskManage/GetRunOverview`，Bearer 令牌 + protobuf），RunOverview 字段全解析（字段表来源 BuvkB/dsh-ugreen-nas catalog.json，该消息无运行时长字段）。返回字段：`cpu`/`cpu_temp`/`mem`/`disk_status`（原有，硬盘状态取 disks 中最严重一块：正常/警告/危险/故障，异常带盘名）、`gpu`、`mem_used`/`mem_total`、`fan_speed`（最高转速）/`fan_count`/`fans[]`、`net_send_rate`/`net_recv_rate`（各网卡求和）/`nets[]`（name/send_rate/recv_rate）、`disk_count`/`disk_temp_max`/`disk_used_percent_max`/`disk_read_rate`/`disk_write_rate`/`disks[]`（每块盘 name/status/status_code/type/type_code/size/temperature/used_percent/read_rate/write_rate）、`volume_read_rate`/`volume_write_rate`，以及汇总文本 `mem_summary`（如「5.6 / 15.4 GiB」）、`disks_summary`（如「6块 正常 ≤40°C」，块数+最严重状态+最高温），供 Homepage customapi 平铺显示（数组字段显示不了）。容量与速率原样返回，推定字节与字节/秒。
  - 令牌开通：桌面端「绿联云」客户端 → 个人中心 → 本地账号 → 访问与授权 → 访问令牌 → 创建（网页控制面板无此入口），只勾**任务监控**（及需要的存储）只读权限；令牌只显示一次，权限建后不可改，缺权限需重建。
- `GET /ikuai/stats`：iKuai 状态。用官方个人 API 令牌（OpenAPI v4，Bearer）调 `/api/v4.0/monitoring/system`。
  - 令牌开通：iKuai 4.0 路由器后台 → 系统设置 → 个人令牌（或账户设置/爱快云 → 新建 API 令牌），只显示一次，创建后立刻复制。返回 `{"cpu":..,"mem":..,"online_devices":..,"connect_num":..,"upload_speed":..,"download_speed":..,"uptime":"x天x小时"}`。
- `GET /proxmox/stats`：Proxmox VE 节点状态。API Token 调 `/api2/json/cluster/resources` + `/nodes/{node}/status`。返回 node/status/cpu/cpu_cores/mem/mem_used/mem_total/swap/rootfs/load1/5/15/uptime/uptime_days/vms/vms_running/lxc/lxc_running/pve_version；装了传感器 mod 时另解析 cpu_temp/board_temp/cpu_freq/cpu_freq_min/max/cpu_power/cpu_governor/nvmes[]（model/size/life_percent/temp/read_tb/write_tb/power_on_hours）/nvme_temp_max，无 mod 这些为 null/空。缓存 30 秒。
  - 令牌开通：PVE 数据中心 → 权限 → API 令牌 → 添加（取消勾选「权限分离」或给令牌 PVEAuditor 角色），填 `user@realm!tokenid=secret` 全串。
- `GET /portainer/stats`：Portainer 容器统计。API Key 调 Docker API。返回 running/stopped/total/running_percent/images/volumes/networks。缓存 30 秒。
  - 令牌开通：Portainer 右上角用户名 → My Account → Access tokens → Add access token。
- `GET /peanut/stats`：PeaNUT UPS 状态。调 `/api/v1/devices/{ups}`，电压等变量缺失时补拉 `/vars` 全表合并；键名点/下划线、值带单位或 `{"value": ...}` 嵌套均容错。返回 battery_charge/battery_runtime/battery_runtime_min/battery_voltage/battery_voltage_nominal/ups_load/ups_status/online/input_voltage/input_voltage_nominal/input_frequency/output_voltage/output_frequency/ups_power/ups_temperature/model。缓存 30 秒。`GET /peanut/raw` 透传原始数据（脱敏）对照变量名。
- `POST /qb/toggle-top`：qBittorrent 暂停/恢复进度最靠前的下载任务（有下载中先暂停它，没有则恢复已暂停中进度最靠前的），返回 `{ok,action,name}`。Homepage 原生 qB widget 只读、customapi 代理不放行动态 endpoint，胶囊按钮借订阅卡 Emby 型 widget 的 Pause 通道 POST 到 `/emby/Sessions/qb/Playing/Pause`，hub 同样处理。qB v5 用 stop/start、v4 自动回退 pause/resume。
- `POST /emby/play/{条目id}`：Emby 继续观看直达播放。Emby web 的 videoosd 播放页不接受条目参数、官方无直达起播 URL，前端先开播放器页让 web 会话上线，再借订阅卡 Emby 型 widget 的 Pause 通道 POST 到 `/emby/Sessions/{条目id}/Playing/Pause`，hub 找 Emby web 会话发远程控制 PlayNow（续播位置查条目 UserData 补齐）；会话未上线回 409，前端重试。
- `GET /mp/subscribe-air`（旧路径 `/subscribe-air` 同样可用）：MoviePilot 订阅下一集播出日期聚合，替代 mp-subscribe-air。服务端拉订阅列表，电视剧逐部拉季排期、电影拉媒体详情，返回数组 `[{media_id,name,type,season,next_episode,next_air_date,release_date}]`，缓存 10 分钟，上游失败回旧缓存。Homepage 迁移：1.0.10 起 hub 同时监听旧 mp-subscribe-air 的 8765 端口，聚合变量不用改、前端不变，可下线 mp-subscribe-air。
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
| Proxmox VE 地址 | PVE 管理地址 | 示例 `https://192.168.1.2:8006` |
| PVE API Token | `user@realm!tokenid=secret` 全串 | Proxmox 卡必填 |
| PVE 节点名 | 留空自动取第一个在线节点 | 空 |
| Portainer 地址 | Portainer 管理地址 | 示例 `http://192.168.1.8:9000` |
| Portainer API Key | Access token | Portainer 卡必填 |
| Portainer 环境 ID | Homepage widget 里 env 的值 | 1 |
| PeaNUT 地址 | PeaNUT 管理地址 | 示例 `http://192.168.1.10:5380` |
| UPS 名 | Homepage widget 里 key 的值 | ups0 |
| PeaNUT 账密 | 开了 Basic 鉴权才填 | 空 |
| Emby 地址 | Emby 局域网地址 | 示例 `http://192.168.1.10:8096` |
| Emby API 密钥 | 与 Homepage Emby widget 同一把 | 继续观看直达播放必填 |
| qBittorrent 地址 | qB WebUI 地址 | 示例 `http://192.168.1.10:8080` |
| qBittorrent 账密 | WebUI 登录账密，胶囊暂停/恢复控制用 | 控制必填 |
| MoviePilot 地址 | MoviePilot 局域网地址 | 示例 `http://192.168.1.10:3000` |
| MoviePilot API Key | MoviePilot API Key | 订阅播出聚合必填 |

镜像在安装时由本地 `app/` 目录构建（`build: ./app`），无需预先发布到 Docker Hub；首次安装需要能拉取 `python:3.12-alpine` 基础镜像。

## Homepage 接入

OpenResty/绿联/iKuai 三张卡 widget 分别指向 hub 的 `/openresty/stats`、`/ugreen/stats`、`/ikuai/stats`，如 OpenResty 卡指向 `http://{{HOMEPAGE_VAR_DOCKER_HOST}}:8766/openresty/stats`（v186 services.yaml 已配好，绿联卡 9 项：CPU/内存/内存占用/GPU/磁盘汇总/CPU 温度/风扇/下载/上传），无需新增 Homepage 环境变量。

## 安全提示

本服务自身无鉴权，只在局域网内使用，**不要把端口映射到公网**；API Key 只存在于本服务环境变量中，不会下发到浏览器。

1Panel API Key 开通：面板左下角用户菜单 → 用户信息 →「API 接口」启用 →「详情」维护 API Key、IP 白名单和有效时间。IP 白名单填 hub 所在网段（如 `192.168.1.0/24`），或全放行 `0.0.0.0/0` + `::/0`（不推荐公网暴露时使用）。
