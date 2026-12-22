# hub 聚合

家里数据聚合服务：把各数据源聚合成简单 JSON 接口，供 Homepage customapi widget 读取。按模块分路由，以后接入更多数据源时加模块即可。

## 接口

- `GET /openresty/stats`：OpenResty 网站统计，经 1Panel 面板 API `POST /api/v2/websites/search` 获取（HMAC-SHA256 签名）。返回 `{"total":..,"running":..,"ssl_days":..,"ssl_expire":".."}`，缓存 5 分钟。上游失败返回 502 与错误信息。
- `GET /panel/stats`：1Panel 概览。面板 API `GET /api/v2/dashboard/base/all/all`（官方 mcp-1panel get_dashboard_info 同接口）+ 网站证书。返回 hostname/os/cpu_cores/cpu_logical_cores/cpu_model/cpu/mem/mem_used/mem_total/mem_available/swap/swap_used/swap_total/disk/disk_used/disk_total/disk_free/disks[]/load1/5/15/load_percent/procs/uptime/uptime_days/uptime_text/net_sent/net_recv/websites/websites_running/apps/databases/cronjobs/ssl_days/ssl_expire。复用 1Panel 面板地址与 API Key，无新增参数。缓存 30 秒。
- `GET /ugreen/stats`：绿联 NAS 状态。官方访问令牌 OpenCLI 接口（`POST /ugreen/opencli/v1/ugreen.taskmgr.internal.grpc/taskserv.TaskManage/GetRunOverview`，Bearer 令牌 + protobuf），RunOverview 字段全解析（字段表来源 BuvkB/dsh-ugreen-nas catalog.json，该消息无运行时长字段）。返回字段：`cpu`/`cpu_temp`/`mem`/`disk_status`（原有，硬盘状态取 disks 中最严重一块：正常/警告/危险/故障，异常带盘名）、`gpu`、`mem_used`/`mem_total`、`fan_speed`（最高转速）/`fan_count`/`fans[]`、`net_send_rate`/`net_recv_rate`（各网卡求和）/`nets[]`（name/send_rate/recv_rate）、`disk_count`/`disk_temp_max`/`disk_used_percent_max`/`disk_read_rate`/`disk_write_rate`/`disks[]`（每块盘 name/status/status_code/type/type_code/size/temperature/used_percent/read_rate/write_rate）、`volume_read_rate`/`volume_write_rate`，以及汇总文本 `mem_summary`（如「5.6 / 15.4 GiB」）、`disks_summary`（如「6块 正常 ≤40°C」，块数+最严重状态+最高温），供 Homepage customapi 平铺显示（数组字段显示不了）。容量与速率原样返回，推定字节与字节/秒。缓存 30 秒。
  - 令牌开通：桌面端「绿联云」客户端 → 个人中心 → 本地账号 → 访问与授权 → 访问令牌 → 创建（网页控制面板无此入口），只勾**任务监控**（及需要的存储）只读权限；令牌只显示一次，权限建后不可改，缺权限需重建。
- `GET /ikuai/stats`：iKuai 状态。用官方个人 API 令牌（OpenAPI v4，Bearer）调 `/api/v4.0/monitoring/system`。
  - 令牌开通：iKuai 4.0 路由器后台 → 系统设置 → 个人令牌（或账户设置/爱快云 → 新建 API 令牌），只显示一次，创建后立刻复制。返回 `{"cpu":..,"mem":..,"online_devices":..,"connect_num":..,"upload_speed":..,"download_speed":..,"uptime":"x天x小时"}`。缓存 15 秒。
- `GET /proxmox/stats`：Proxmox VE 节点状态。API Token 调 `/api2/json/cluster/resources` + `/nodes/{node}/status`。返回 node/status/cpu/cpu_cores/mem/mem_used/mem_total/swap/rootfs/load1/5/15/uptime/uptime_days/vms/vms_running/lxc/lxc_running/pve_version；装了传感器 mod 时另解析 cpu_temp/board_temp/cpu_freq/cpu_freq_min/max/cpu_power/cpu_governor/nvmes[]（model/size/life_percent/temp/read_tb/write_tb/power_on_hours）/nvme_temp_max，无 mod 这些为 null/空。缓存 30 秒。`GET /proxmox/raw` 透传节点状态原始 JSON（脱敏，调试传感器字段格式用）。
  - 令牌开通：PVE 数据中心 → 权限 → API 令牌 → 添加（取消勾选「权限分离」或给令牌 PVEAuditor 角色），填 `user@realm!tokenid=secret` 全串。
- `GET /portainer/stats`：Portainer 容器统计。API Key 调 Docker API。返回 running/stopped/total/running_percent/images/volumes/networks。缓存 30 秒。
  - 令牌开通：Portainer 右上角用户名 → My Account → Access tokens → Add access token。
- `GET /peanut/stats`：PeaNUT UPS 状态。调 `/api/v1/devices/{ups}`，电压等变量缺失时补拉 `/vars` 全表合并；键名点/下划线、值带单位或 `{"value": ...}` 嵌套均容错。返回 battery_charge/battery_runtime/battery_runtime_min/battery_voltage/battery_voltage_nominal/ups_load/ups_status/online/input_voltage/input_voltage_nominal/input_frequency/output_voltage/output_frequency/ups_power/ups_temperature/model。缓存 30 秒。`GET /peanut/raw` 透传原始数据（脱敏）对照变量名。
- `GET /mp/subscribe-air`（旧路径 `/subscribe-air` 同样可用）：MoviePilot 订阅下一集播出日期聚合，替代 mp-subscribe-air。服务端拉订阅列表，电视剧逐部拉季排期、电影拉媒体详情，返回数组 `[{media_id,name,type,season,next_episode,next_air_date,release_date}]`，缓存 10 分钟，上游失败回旧缓存。Homepage 迁移：聚合变量 `HOMEPAGE_VAR_MP_AGGREGATOR` 改指 hub 端口 8766（旧路径 `/subscribe-air` 不变），验证后可下线 mp-subscribe-air。
- `GET /lol/bilibili`：LoL B站关联聚合。拉哔哩哔哩英雄联盟赛事官方号（mid 50329118）的合集/系列列表并解析稿件标题（如「【2026全球总决赛】11月6日 DK vs BLG」）为 `{league,year,split,month,day,teams,title,bvid,url}`。LPL 自 2025 年起每年三个赛段、合集按赛段分开建：最新年份一/二/三赛段合集全取，外加无年份的跨年复用合集（如「LPL第三赛段」一个合集装两年第三赛段）和上一年最高赛段合集做跨年过渡，非赛段合集（全明星采访等）不取；FST（全球先锋赛）/Worlds/MSI/EWC 每年一届、按年建合集，最新年与上一年全部合集全取（同年赛季合集与系列并存、稿件不完全重叠时靠 bvid 去重，如「英雄联盟S16」赛季合集按 Worlds 认；无年份旧通用合集不取；EWC 目前只有 2026 合集）。最新合集按 (年份, 赛段序号) 识别、不按视频总数（新赛段刚开视频少），复用合集的年份以稿件标题为准。返回 `{mid,lists_url,collections:{联赛:{name,url,year,split,total}},videos:[...],live:{live_status,room_id,url,title},updated_at}`。取数按赛程走、不全天高频查：直播状态（6 号直播间）只在比赛时间查、缓存 60 秒；比赛日及完赛后回放还没出的 72 小时内合集/回放缓存 30 分钟补查（回放全部到齐提前停）；无比赛合集缓存 12 小时、不查直播。合集稿件增量取数：刷新先拉合集列表比对各合集稿件总数，没变化的合集用上次解析结果、不拉稿件页，只有总数变化/新合集才拉它自己的稿件（全量一次约 26 个 B站请求，增量无变化只剩列表 4 个）。赛程读 LoL 官方接口，需在安装表单填 `LOL_ESPORTS_API_KEY`（与 Homepage LoL widget 同一个 key，可选）；留空或赛程接口失败时退回全天合集 30 分钟/直播 60 秒。上游失败回旧缓存或兜底链接，不报错。Homepage LoL 卡据此：已完赛悬停播放钮跳回放、直播跳直播间、未开赛跳合集。其余可选环境变量：`LOL_BILI_MID`/`LOL_BILI_LIVE_ROOM`/`LOL_BILI_CACHE_TTL`/`LOL_BILI_IDLE_TTL`。
- `GET /astro`：本地天文计算（零密钥、零外部 API）。按表单填写的纬度/经度/城市名返回日出、日落、昼长、月出、月落、月龄、月亮亮面比例、月相名、盈亏、下次满月与当前是否白天，供 Homepage 月相卡按昼夜切换月面颜色。
- `GET /holiday`：节假日与节气。法定假期数据取 holiday-cn 年度 JSON 并缓存 24 小时（上游失败回旧缓存），农历与二十四节气本地推算；返回下一个法定假期与连休天数、距周末、最近调休上班、农历日期、节气/重大节日及习俗文案与大卡判定（当天大卡、临近 3 天中等提示、平时隐藏）。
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
| PeaNUT 用户名 | 开了 Basic 鉴权才填 | 空 |
| PeaNUT 密码 | 开了 Basic 鉴权才填 | 空 |
| MoviePilot 地址 | MoviePilot 局域网地址 | 示例 `http://192.168.1.10:3000` |
| MoviePilot API Key | MoviePilot API Key | 订阅播出聚合必填 |
| 纬度 | 天文计算用纬度 | 默认北京坐标占位 |
| 经度 | 天文计算用经度 | 默认北京坐标占位 |
| 城市名 | 月相卡显示的城市名 | 北京 |

镜像为预构建的 `ghcr.io/ray2023m/hub:<版本>`（当前 1.0.21），安装时直接拉取。

## Homepage 接入

各卡 widget 分别指向 hub 对应接口（`/openresty/stats`、`/panel/stats`、`/ugreen/stats`、`/ikuai/stats`、`/proxmox/stats`、`/peanut/stats`、`/mp/subscribe-air`、`/lol/bilibili`），如 OpenResty 卡指向 `http://{{HOMEPAGE_VAR_DOCKER_HOST}}:8766/openresty/stats`，无需新增 Homepage 环境变量。Emby/qBittorrent 不经 hub：Homepage 用其原生 widget，继续观看直接跳 Emby 本体播放。

## 安全提示

本服务自身无鉴权，只在局域网内使用，**不要把端口映射到公网**；API Key 只存在于本服务环境变量中，不会下发到浏览器。

1Panel API Key 开通：面板左下角用户菜单 → 用户信息 →「API 接口」启用 →「详情」维护 API Key、IP 白名单和有效时间。IP 白名单填 hub 所在网段（如 `192.168.1.0/24`），或全放行 `0.0.0.0/0` + `::/0`（不推荐公网暴露时使用）。
