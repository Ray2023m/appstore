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
- `GET /lol/bilibili`：LoL B站关联聚合。拉哔哩哔哩英雄联盟赛事官方号（mid 50329118）的合集/系列列表并解析稿件标题（如「【2026全球总决赛】11月6日 DK vs BLG」）为 `{league,year,split,month,day,teams,title,bvid,url}`。LPL 自 2025 年起每年三个赛段、合集按赛段分开建：最新年份一/二/三赛段合集全取，外加无年份的跨年复用合集（如「LPL第三赛段」一个合集装两年第三赛段）和上一年最高赛段合集做跨年过渡，非赛段合集（全明星采访等）不取；FST（全球先锋赛）/Worlds/MSI/EWC 每年一届、按年建合集，最新年与上一年全部合集全取（同年赛季合集与系列并存、稿件不完全重叠时靠 bvid 去重，如「英雄联盟S16」赛季合集按 Worlds 认；无年份旧通用合集不取；EWC 目前只有 2026 合集）。最新合集按 (年份, 赛段序号) 识别、不按视频总数（新赛段刚开视频少），复用合集的年份以稿件标题为准。返回 `{mid,lists_url,collections:{联赛:{name,url,year,split,total}},videos:[...],live:{live_status,room_id,url,title},updated_at}`。取数按赛程走、不全天高频查：直播状态（6 号直播间）只在比赛时间查、缓存 60 秒；比赛日及完赛后回放还没出的 72 小时内合集/回放缓存 30 分钟补查（回放全部到齐提前停）；无比赛合集缓存 12 小时、不查直播。合集稿件增量取数：刷新先拉合集列表比对各合集稿件总数，没变化的合集用上次解析结果、不拉稿件页，只有总数变化/新合集才拉它自己的稿件（全量一次约 26 个 B站请求，增量无变化只剩列表 4 个）。赛程读 LoL 官方接口，需在变量文件填 `LOL_ESPORTS_API_KEY`（与 Homepage LoL widget 同一个 key，可选）；留空或赛程接口失败时退回全天合集 30 分钟/直播 60 秒。上游失败回旧缓存或兜底链接，不报错。Homepage LoL 卡据此：已完赛悬停播放钮跳回放、直播跳直播间、未开赛跳合集。其余可选环境变量：`LOL_BILI_MID`/`LOL_BILI_LIVE_ROOM`/`LOL_BILI_CACHE_TTL`/`LOL_BILI_IDLE_TTL`。
- `GET /astro`：日出日落/昼长/月出月落/月相亮面，本地天文计算无外部 API，经纬度与城市名填变量文件 `ASTRO_LAT/ASTRO_LON/ASTRO_CITY`。
- `GET /holiday`：法定假期（holiday-cn 缓存）+ 农历/二十四节气/重大节日判定与习俗文案。
- `GET /openbox`：Open-Box 聚合（1.0.26 扩展，1.0.27 修复业务组判定）。返回 `{updated_at,errors,overview,resources,history,sites,traffic,counts,groups}`：`overview` 连接概览（连接数/活跃终端/累计流量/内核内存、服务端采样相减的上下行速率、按来源 IP 聚合的终端 Top 10、按流量降序的连接 Top 15）；`resources` 系统资源（CPU 总占用与逐核、内存总量/可用/已用及 Open-Box 面板/内核/桥接占用，字节）；`history` 服务端采样环形缓冲 60 点（CPU/内存/连接/终端/速率，请求驱动追加、间隔小于 2 秒不重复）；`sites` 百度/Google/OpenAI/Telegram 四站延时与历史（测速 POST 只在 `/openbox` 被请求时触发、至多每 60 秒一次）；`traffic` 上月+当月流量（`months` 含直连、`months_no_direct` 不含直连，各含总计与逐日）；`counts` 业务策略组/节点/订阅计数；`groups` 全部策略组（地区组也在内，供前端穿透），每组含当前节点、`business` 业务组标记（Selector 且不被 GLOBAL 以外的其他组引用、非 GLOBAL/DIRECT/REJECT、非 -自动/-手动/-手选/-负载/-故转/-自建/-住宅 子组，前端只显示业务卡）、`filtered` 解锁过滤计数（无则 null）、`chain` 沿当前节点跟随到末端节点的组链，成员含类型/UDP/XUDP/延时（延时历史优先、0 或无为 null）/节点评分/订阅归属/是否子组及子组成员数与可用数。各路并行取数独立缓存：连接/资源 4 秒，策略组/订阅/延时/评分/解锁/故转/站点历史 30 秒，流量 300 秒；核心路（connections/proxies/resources）失败进 `errors`，辅助路失败降级进 `warnings` 不报错、其余照常返回，connections 与 proxies 都失败回 502；订阅归属取 groups 路，providers 接口被上游硬封 API Key 不再请求。`POST /openbox/select` 切换 Selector 组节点，body `{group,name}`：白名单校验（组存在、为 Selector、节点在组内）后转发上游并回读确认当前节点才回 `{ok:true,group,now}`。另有兼容通道 `POST /emby/Sessions/<sessionId>/Playing/Pause?api_key=<HUB_TOKEN>`（1.0.24 起）：Homepage proxy 丢弃浏览器 POST body，customapi 切不了节点，故借道 Homepage emby widget 的 Pause segments 通道，`sessionId` 为 base64url(JSON `{group,name}`) 无填充、`api_key` 须等于 `HUB_TOKEN`，白名单与回读确认逻辑与 `/openbox/select` 共用；Homepage 侧把切换锚点 widget 配成 `type: emby`、`url` 指 hub、`key` 填与 `HUB_TOKEN` 同值即可（widget 自发的 Sessions/Counts 请求 hub 回 404，锚点卡隐藏不显示）。1.0.25 起变量文件同名键以后出现的为准（升级追加的新键填在文件末尾也生效），失败报错带目标地址，启动日志打印 Open-Box 目标与密钥/令牌是否已配置（不打印值）。变量文件填 `OPENBOX_URL`（示例 `http://192.168.1.2:3036`，改成自己的旁路由地址）、`OPENBOX_API_KEY`（只看填只读密钥，切节点需可写密钥，只存 hub 不下发浏览器）、`HUB_TOKEN`（自己定一串随机字符）。配了 `HUB_TOKEN` 后 `/openbox` 读写都须带请求头 `X-Hub-Token` 同值（Homepage widget 头注入），节点切换只有配了才放行、未配拒绝写操作；未配时 `GET /openbox` 放行，但连接明细含访问域名，建议配置 `HUB_TOKEN`。
- `GET /health`：健康检查，返回 `ok`。

## 安装参数（无表单，全部填变量文件）

1.0.22 起安装时没有表单。变量全部填在应用目录的 `data/hub.env`（首次安装自动由模板 `data/hub.env.example` 生成），改完重启应用生效；该文件在应用数据目录里，升级不会覆盖。端口固定 8766。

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
| Open-Box 地址 | 旁路由 Open-Box 地址 | 示例 `http://192.168.1.2:3036` |
| Open-Box 访问密钥 | Bearer 密钥；只看填只读、切节点填可写 | Open-Box 卡必填 |
| hub 令牌 | `HUB_TOKEN`，`/openbox` 读写校验 `X-Hub-Token` 头 | 建议配置，切节点必填 |

镜像为预构建的 `ghcr.io/ray2023m/hub:<版本>`（当前 1.0.27），安装时直接拉取。

## Homepage 接入

各卡 widget 分别指向 hub 对应接口（`/openresty/stats`、`/panel/stats`、`/ugreen/stats`、`/ikuai/stats`、`/proxmox/stats`、`/peanut/stats`、`/mp/subscribe-air`、`/lol/bilibili`），如 OpenResty 卡指向 `http://{{HOMEPAGE_VAR_DOCKER_HOST}}:8766/openresty/stats`，无需新增 Homepage 环境变量。Emby/qBittorrent 不经 hub：Homepage 用其原生 widget，继续观看直接跳 Emby 本体播放。

## 安全提示

本服务自身无鉴权，只在局域网内使用，**不要把端口映射到公网**；API Key 只存在于本服务环境变量中，不会下发到浏览器。

1Panel API Key 开通：面板左下角用户菜单 → 用户信息 →「API 接口」启用 →「详情」维护 API Key、IP 白名单和有效时间。IP 白名单填 hub 所在网段（如 `192.168.1.0/24`），或全放行 `0.0.0.0/0` + `::/0`（不推荐公网暴露时使用）。
