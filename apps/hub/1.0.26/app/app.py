#!/usr/bin/env python3
"""hub — 家里数据聚合服务。

把各数据源聚合成简单 JSON 接口供 Homepage customapi widget 读取。
按模块分路由，新增数据源时加一个模块函数并在 ROUTES 注册即可。

当前模块：
  GET /openresty/stats  OpenResty 网站统计（经 1Panel 面板 API /api/v2/websites/search）
  GET /panel/stats      1Panel 概览（面板 API /api/v2/dashboard/base/all/all + 网站证书）
  GET /ugreen/stats     绿联 NAS 状态（官方访问令牌 OpenCLI）
  GET /ikuai/stats      iKuai 路由器状态（4.0 API 令牌）
  GET /proxmox/stats    Proxmox VE 节点状态（API Token；传感器 mod 字段有则解析）
  GET /portainer/stats  Portainer 容器统计（API Key）
  GET /peanut/stats     PeaNUT UPS 状态（Basic 账密可选）
  GET /peanut/raw       PeaNUT 原始数据透传（调试对照变量名）
  GET /health           健康检查
  GET /mp/subscribe-air MoviePilot 订阅下一集播出日期聚合（替代
                        mp-subscribe-air；旧路径 /subscribe-air 同样可用，
                        Homepage 聚合变量改指 hub 端口即可迁移）
  GET /openbox          Open-Box 聚合（连接概览/终端/Top 连接、系统资源、
                        服务端采样历史 60 点、四站延时、上月+当月流量、
                        全部策略组与成员延时/评分/订阅归属、业务组标记；
                        各路并行取数独立缓存：连接/资源 4 秒、组/订阅/
                        延时等 30 秒、流量 300 秒，站点测速 POST 至多
                        每 60 秒一次；单路失败进 errors，connections 与
                        proxies 都失败回 502。速率由累计流量采样相减，
                        首次为 null。配了 HUB_TOKEN 时须带 X-Hub-Token 头）
  POST /openbox/select  切换 Selector 策略组节点（body {group,name}，
                        须配 HUB_TOKEN 并带 X-Hub-Token 头；白名单校验
                        后转发上游 PUT 并回读确认 now 才算成功）
  POST /emby/Sessions/<sessionId>/Playing/Pause?api_key=<HUB_TOKEN>
                        上一条的兼容通道：Homepage proxy 丢弃浏览器
                        POST body，customapi 切不了节点；借道其 emby
                        widget 的 Pause segments 通道（与 Emby 暂停
                        同款），sessionId 为 base64url(JSON
                        {group,name}) 无填充，api_key 须等于
                        HUB_TOKEN，其余白名单/回读逻辑与上一条共用
  GET /astro            日出日落/月相本地天文计算（无外部 API）
  GET /holiday          法定假期（holiday-cn 缓存）+ 农历/节气/重大节日
  GET /lol/bilibili     LoL B站官方号合集/回放/直播聚合（按赛程取数：
                        比赛日合集/回放缓存 30 分钟、直播只在比赛
                        时间查且缓存 60 秒；无比赛合集缓存 12 小时、
                        不查直播。需 LOL_ESPORTS_API_KEY 读赛程，
                        未填时退回全天 30 分钟/60 秒）

纯标准库，无第三方依赖。环境变量：
  PANEL_URL   1Panel 面板地址，默认 http://127.0.0.1:8080
  PANEL_API_KEY 1Panel 面板 API Key（必填，左下角用户→用户信息→API 接口→详情）
  PORT        监听端口，默认 8766
  CACHE_TTL   结果缓存秒数，默认 300
  UGREEN_URL  绿联 NAS 地址，默认 https://192.168.1.10:9443
  UGREEN_API_TOKEN  绿联官方访问令牌（桌面端绿联云→个人中心→本地账号→访问与授权→访问令牌创建，勾任务监控只读）
  IKUAI_URL   iKuai 地址，默认 http://192.168.1.1
  IKUAI_API_TOKEN  iKuai 4.0 个人 API 令牌
  PVE_URL     Proxmox VE 地址，默认 https://192.168.1.2:8006
  PVE_TOKEN   PVE API Token，格式 user@realm!tokenid=secret（数据中心→权限→API 令牌创建，取消勾选权限分离或给 PVEAuditor）
  PVE_NODE    节点名，留空自动取第一个在线节点
  PORTAINER_URL Portainer 地址，默认 http://192.168.1.8:9000
  PORTAINER_API_KEY Portainer API Key（My Account→Access tokens 创建）
  PORTAINER_ENV 环境 ID，默认 1（Homepage widget 里 env 的值）
  PEANUT_URL  PeaNUT 地址，默认 http://192.168.1.10:5380
  PEANUT_UPS  UPS 名，默认 ups0（Homepage widget 里 key 的值）
  PEANUT_USERNAME/PEANUT_PASSWORD PeaNUT Basic 账密（未开鉴权可留空）
  MP_URL      MoviePilot 地址，默认 http://192.168.1.10:3000
  MP_API_KEY  MoviePilot API Key（订阅播出聚合用，请求头 X-API-KEY）
  LOL_BILI_MID  B站英雄联盟赛事官方号 mid，默认 50329118
  LOL_BILI_CACHE_TTL  比赛日合集/回放缓存秒数，默认 1800
  LOL_BILI_IDLE_TTL   无比赛时合集/回放缓存秒数，默认 43200（12 小时）
  LOL_ESPORTS_API_KEY LoL 赛程接口 key（与 Homepage LoL widget 同一个），
                      填了才按赛程取数；留空退回全天 30 分钟/60 秒
  OPENBOX_URL   Open-Box 地址，默认 http://192.168.1.2:3036（改成自己的）
  OPENBOX_API_KEY Open-Box 访问密钥（Bearer；切节点需可写密钥，只读密钥
                  只能看不能切）。只存 hub.env，不下发浏览器
  HUB_TOKEN     hub 自身令牌：配了之后 /openbox 读写都须带 X-Hub-Token 头，
                且 POST /openbox/select 只有配了才放行（未配拒绝写操作）。
                建议配置，连接明细含访问域名，不要裸奔
  ASTRO_LAT/ASTRO_LON 天文计算经纬度，默认北京 39.9042/116.4074
  ASTRO_CITY          天文卡显示的城市名，默认北京
  ASTRO_TZ_OFFSET     时区偏移小时数，默认 8
"""
import hashlib
import html
import hmac
import base64
import json
import os
import re
import ssl
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def _load_env_file():
    """无表单版：变量填在 data/hub.env（挂载到 /data），启动时读入。
    已存在的真实环境变量优先，文件里的只补缺。"""
    path = os.environ.get("HUB_ENV_FILE", "/data/hub.env")
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return
    real_env = set(os.environ)
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        # 文件内同名键以后出现的为准：升级追加新键在文件末尾，
        # 若上面留有旧占位行，用户填在下面那行必须生效。
        if key and key not in real_env:
            os.environ[key] = value


_load_env_file()

PANEL_URL = os.environ.get("PANEL_URL", "http://127.0.0.1:8080").rstrip("/")
PANEL_API_KEY = os.environ.get("PANEL_API_KEY", "")
PORT = int(os.environ.get("PORT", "8766"))
CACHE_TTL = int(os.environ.get("CACHE_TTL", "300"))
TIMEOUT = float(os.environ.get("TIMEOUT", "15"))


def log(msg):
    print(f"[hub] {msg}", file=sys.stderr, flush=True)


# ---------- 通用缓存 ----------
_cache = {}
_cache_lock = threading.Lock()


def cached(key, producer, ttl=None):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < (CACHE_TTL if ttl is None else ttl):
            return hit[1]
    data = producer()
    with _cache_lock:
        _cache[key] = (now, data)
    return data


# ---------- 1Panel 面板 API 客户端 ----------
def panel_api(method, path, payload=None):
    """调面板 /api/v2 接口，HMAC-SHA256 签名，返回 data 对象。失败抛异常。

    官方文档 https://1panel-dev.github.io/docs/v2/dev_manual/api_manual/
    1Panel-Token = hmac_sha256(API_KEY, '1panel:' + timestamp) hex
    响应信封 {code, data, message}，code=200 成功。
    """
    if not PANEL_API_KEY:
        raise RuntimeError("PANEL_API_KEY 未配置")
    ts = str(int(time.time()))
    token = hmac.new(PANEL_API_KEY.encode(), f"1panel:{ts}".encode(),
                     hashlib.sha256).hexdigest()
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(PANEL_URL + "/api/v2" + path, data=body, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("1Panel-Token", token)
    req.add_header("1Panel-Timestamp", ts)
    ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            payload_resp = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"1Panel API HTTP {e.code}: {e.read()[:200]!r}")
    if payload_resp.get("code") != 200:
        raise RuntimeError(f"1Panel API code={payload_resp.get('code')}: {payload_resp.get('message')}")
    return payload_resp.get("data") or {}


# ---------- 模块：OpenResty / 1Panel 概览 ----------
def _panel_websites():
    # POST /api/v2/websites/search，返回 data.{total,items[]}
    # items 含 status（Running/Stopped）、sslExpireDate（ISO 时间）
    result = panel_api("POST", "/websites/search",
                       {"page": 1, "pageSize": 500, "name": "",
                        "order": "null", "orderBy": "created_at"})
    return result.get("items", []) if isinstance(result, dict) else []


def _ssl_fields(items):
    # 证书到期取最早的一张
    expires = []
    for i in items:
        raw = i.get("sslExpireDate")
        if raw:
            try:
                expires.append(datetime.fromisoformat(raw.replace("Z", "+00:00")))
            except ValueError:
                pass
    if not expires:
        return None, ""
    soonest = min(expires)
    return (soonest - datetime.now(timezone.utc)).days, soonest.strftime("%Y-%m-%d")


def openresty_stats():
    items = _panel_websites()
    ssl_days, ssl_expire = _ssl_fields(items)
    return {
        "total": len(items),
        "running": sum(1 for i in items
                       if str(i.get("status", "")).lower() == "running"),
        "ssl_days": ssl_days,
        "ssl_expire": ssl_expire,
    }


def _round1(v):
    return round(v, 1) if isinstance(v, (int, float)) else None


def panel_stats():
    # GET /api/v2/dashboard/base/all/all（官方 mcp-1panel get_dashboard_info 同接口）
    # 返回 websiteNumber/databaseNumber/cronjobNumber/appInstalledNumber、
    # hostname/os/cpuCores/cpuModelName、currentInfo{uptime/load*/cpu*Percent/
    # memory*/swap*/netBytes*/diskData[]}。证书天数另查 websites/search。
    data = panel_api("GET", "/dashboard/base/all/all")
    if not isinstance(data, dict):
        data = {}
    cur = data.get("currentInfo") or {}
    disks = cur.get("diskData") or []
    if isinstance(disks, dict):
        disks = [disks]
    disk = next((d for d in disks if d.get("path") == "/"), None)
    if disk is None and disks:
        disk = max(disks, key=lambda d: d.get("total") or 0)
    disk = disk or {}
    items = _panel_websites()
    ssl_days, ssl_expire = _ssl_fields(items)
    uptime = cur.get("uptime")
    return {
        "hostname": data.get("hostname"),
        "os": data.get("os"),
        "cpu_cores": data.get("cpuCores"),
        "cpu_logical_cores": data.get("cpuLogicalCores"),
        "cpu_model": data.get("cpuModelName"),
        "cpu": _round1(cur.get("cpuUsedPercent", cur.get("cpuPercent"))),
        "mem": _round1(cur.get("memoryUsedPercent")),
        "mem_used": cur.get("memoryUsed"),
        "mem_total": cur.get("memoryTotal"),
        "mem_available": cur.get("memoryAvailable"),
        "swap": _round1(cur.get("swapMemoryUsedPercent")),
        "swap_used": cur.get("swapMemoryUsed"),
        "swap_total": cur.get("swapMemoryTotal"),
        "disk": _round1(disk.get("usedPercent")),
        "disk_used": disk.get("used"),
        "disk_total": disk.get("total"),
        "disk_free": disk.get("free"),
        "disks": disks,
        "load1": cur.get("load1"),
        "load5": cur.get("load5"),
        "load15": cur.get("load15"),
        "load_percent": _round1(cur.get("loadUsagePercent")),
        "procs": cur.get("procs"),
        "uptime": uptime,
        "uptime_days": round(uptime / 86400, 1)
                       if isinstance(uptime, (int, float)) else None,
        "uptime_text": cur.get("timeSinceUptime"),
        "net_sent": cur.get("netBytesSent"),
        "net_recv": cur.get("netBytesRecv"),
        "websites": data.get("websiteNumber", len(items)),
        "websites_running": sum(1 for i in items
                                if str(i.get("status", "")).lower() == "running"),
        "apps": data.get("appInstalledNumber"),
        "databases": data.get("databaseNumber"),
        "cronjobs": data.get("cronjobNumber"),
        "ssl_days": ssl_days,
        "ssl_expire": ssl_expire,
    }


# ---------- 模块：绿联 NAS（UGOS Pro） ----------
UGREEN_API_TOKEN = os.environ.get("UGREEN_API_TOKEN", "")


def _normalize_ugreen_url(raw):
    """规范化绿联地址，避免常见填法直接超时。

    UGOS 管理口默认 HTTPS 9443 / HTTP 9999，OpenCLI 在管理口根路径下。
    - 裸 IP/主机名自动补 https://，IP 且无端口自动补 9443
    - http://…:9443、https://…:9999 这种协议端口不匹配自动纠正
    - 浏览器地址的 /desktop/ 后缀去掉（OpenCLI 在站点根路径）
    正确填法：https://<NAS 局域网 IP>:9443，不要填域名（容器内 DNS
    可能解析到 fake-ip 导致超时），也不要填反代域名。
    """
    from urllib.parse import urlparse, urlunparse
    value = (raw or "").strip()
    if not value:
        return ""
    if "://" not in value:
        value = "https://" + value
    u = urlparse(value)
    scheme = u.scheme.lower()
    host = u.hostname or ""
    port = u.port
    is_ip = all(c.isdigit() or c == "." for c in host) and host.count(".") == 3
    if scheme == "http" and port == 9443:
        scheme = "https"
    elif scheme == "https" and port == 9999:
        scheme = "http"
    elif scheme == "https" and port is None and is_ip:
        port = 9443
    path = u.path.rstrip("/")
    if path.lower().endswith("/desktop"):
        path = path[: -len("/desktop")]
    netloc = host if port is None else f"{host}:{port}"
    return urlunparse((scheme, netloc, path, "", "", "")).rstrip("/")


UGREEN_URL = _normalize_ugreen_url(
    os.environ.get("UGREEN_URL", "https://192.168.1.10:9443"))


def _pb_varint(data, i):
    shift = result = 0
    while True:
        b = data[i]; i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7


def _pb_fields(data):
    """通用 protobuf 解码：返回 {field_number: [(wire_type, value), ...]}"""
    fields, i = {}, 0
    while i < len(data):
        tag, i = _pb_varint(data, i)
        num, wire = tag >> 3, tag & 7
        if wire == 0:
            val, i = _pb_varint(data, i)
        elif wire == 1:
            val = struct.unpack("<d", data[i:i+8])[0]; i += 8
        elif wire == 2:
            length, i = _pb_varint(data, i)
            val = data[i:i+length]; i += length
        elif wire == 5:
            val = struct.unpack("<f", data[i:i+4])[0]; i += 4
        else:
            raise RuntimeError(f"protobuf wire type {wire} 不支持")
        fields.setdefault(num, []).append((wire, val))
    return fields


def _ugreen_opencli(method_path):
    """官方访问令牌调 OpenCLI：POST /ugreen/opencli/v1/<socket>/<method>，protobuf。"""
    if not UGREEN_URL:
        raise RuntimeError("UGREEN_URL 未配置，应填 https://<NAS 局域网 IP>:9443")
    url = UGREEN_URL + "/ugreen/opencli/v1/" + method_path
    req = urllib.request.Request(url, data=b"", method="POST")
    req.add_header("Authorization", f"Bearer {UGREEN_API_TOKEN}")
    req.add_header("Content-Type", "application/x-protobuf")
    req.add_header("Accept", "application/x-protobuf")
    req.add_header("X-OpenCLI-Body-Format", "protobuf")
    req.add_header("User-Agent", "hub/1.0.7")
    ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            code = resp.headers.get("X-GRPC-Code", "0")
            body = resp.read()
            if code != "0":
                raise RuntimeError(f"OpenCLI gRPC code={code}: {body[:200]!r}")
            return body
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"OpenCLI HTTP {e.code}: {e.read()[:200]!r}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        # 带上目标地址方便定位（不含令牌）；超时多为地址填错/不可达
        raise RuntimeError(
            f"绿联连接失败 {UGREEN_URL}: {e}；请确认 UGREEN_URL 填的是 "
            "https://<NAS 局域网 IP>:9443（不要填域名/反代地址，"
            "不要保留示例地址）")


# disk.DiskStatus 枚举（UGOS descriptor）：0 UNSUPPORTED 1 GOOD
# 2 WARNING 3 DANGER 4 FAULT；数值越大越严重
_DISK_STATUS_ZH = {0: "不支持", 1: "正常", 2: "警告", 3: "危险", 4: "故障"}
# disk.DiskBlockType 枚举：0 UNKNOWN 1 INTERNAL_HDD 2 INTERNAL_SSD 3 INTERNAL_NVME
_DISK_TYPE_ZH = {0: "未知", 1: "HDD", 2: "SSD", 3: "NVMe"}


def _pb_get(f, num, default=None):
    return f[num][0][1] if num in f else default


def _pb_str(f, num):
    raw = _pb_get(f, num)
    return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else ""


def _ugreen_disks(f):
    """解析 RunOverview.disks（字段 9，repeated OverviewDisk）全部字段。

    OverviewDisk: 1 name(string) 2 status(enum DiskStatus)
    3 disk_type(enum DiskBlockType) 4 size(uint64) 5 temperature(int32)
    6 used_percent(double) 7 read_rate(uint64) 8 write_rate(uint64)
    字段表来源：BuvkB/dsh-ugreen-nas lib/catalog.json（UGOS 1.21
    descriptor 提取）。size/read_rate/write_rate 原样返回（推定
    字节与字节/秒，待真实 NAS 数据核对量级）。
    """
    disks = []
    for wire, raw in f.get(9, []):
        if wire != 2:
            continue
        df = _pb_fields(raw)
        status = _pb_get(df, 2, 0)
        dtype = _pb_get(df, 3, 0)
        used = _pb_get(df, 6)
        disks.append({
            "name": _pb_str(df, 1),
            "status": _DISK_STATUS_ZH.get(status, f"未知({status})"),
            "status_code": status,
            "type": _DISK_TYPE_ZH.get(dtype, f"未知({dtype})"),
            "type_code": dtype,
            "size": _pb_get(df, 4),
            "temperature": _pb_get(df, 5),
            "used_percent": round(used, 1) if used is not None else None,
            "read_rate": _pb_get(df, 7),
            "write_rate": _pb_get(df, 8),
        })
    return disks


def _ugreen_disk_status(disks):
    """硬盘状态汇总：取最严重一块；全正常「正常」，异常带盘名。"""
    if not disks:
        return ""
    worst = max(disks, key=lambda d: d["status_code"])
    if worst["status_code"] > 1 and worst["name"]:
        return f"{worst['status']}（{worst['name']}）"
    return worst["status"]


def _fmt_gib(n):
    """字节转 GiB 一位小数（截图同款单位）；无数据返回空串。"""
    if n is None:
        return ""
    return f"{n / 1024 ** 3:.1f}"


def _ugreen_mem_summary(used, total):
    """内存占用汇总文本，如「5.6 / 15.4 GiB」，供 Homepage 平铺显示。"""
    if used is None or total is None:
        return ""
    return f"{_fmt_gib(used)} / {_fmt_gib(total)} GiB"


def _ugreen_disks_summary(disks):
    """磁盘汇总文本，如「6块 正常 ≤40°C」：块数+最严重状态+最高温。

    Homepage customapi 只能平铺字段、显示不了 disks[] 数组，
    用一行汇总替代截图里的磁盘表；异常时状态带盘名（同 disk_status）。
    """
    if not disks:
        return ""
    text = f"{len(disks)}块 {_ugreen_disk_status(disks)}"
    temps = [d["temperature"] for d in disks if d["temperature"] is not None]
    if temps:
        text += f" ≤{max(temps)}°C"
    return text


def _ugreen_stats_token():
    # taskcenter.RunOverview 完整字段表（catalog.json）：
    # 1 cpu_used_percent(double) 2 cpu_temperature(int32)
    # 3 gpu_used_percent(double) 4 mem_used_percent(double)
    # 5 mem_used(uint64) 6 mem_total(uint64)
    # 7 device_fans(repeated OverviewFan{1 speed int32})
    # 8 nets(repeated OverviewNet{1 name 2 send_rate 3 recv_rate})
    # 9 disks(repeated OverviewDisk，见 _ugreen_disks)
    # 10 volume_read_rate(uint64) 11 volume_write_rate(uint64)
    # 该消息无运行时长字段。mem_used/mem_total/速率原样返回
    # （推定字节与字节/秒，待真实 NAS 数据核对量级）。
    body = _ugreen_opencli(
        "ugreen.taskmgr.internal.grpc/taskserv.TaskManage/GetRunOverview")
    f = _pb_fields(body)

    def pct(num):
        v = _pb_get(f, num)
        return round(v, 1) if v is not None else None

    fans = []
    for wire, raw in f.get(7, []):
        if wire == 2:
            fans.append({"speed": _pb_get(_pb_fields(raw), 1)})
    fan_speeds = [x["speed"] for x in fans if x["speed"] is not None]

    nets = []
    for wire, raw in f.get(8, []):
        if wire != 2:
            continue
        nf = _pb_fields(raw)
        nets.append({
            "name": _pb_str(nf, 1),
            "send_rate": _pb_get(nf, 2),
            "recv_rate": _pb_get(nf, 3),
        })

    disks = _ugreen_disks(f)
    disk_temps = [d["temperature"] for d in disks if d["temperature"] is not None]
    disk_used = [d["used_percent"] for d in disks if d["used_percent"] is not None]

    return {
        # 原有字段（Homepage v184 兼容）
        "cpu": pct(1),
        "cpu_temp": _pb_get(f, 2),
        "mem": pct(4),
        "disk_status": _ugreen_disk_status(disks),
        # 新增：GPU / 内存用量
        "gpu": pct(3),
        "mem_used": _pb_get(f, 5),
        "mem_total": _pb_get(f, 6),
        # 汇总文本（Homepage customapi 平铺用，v186 绿联卡）
        "mem_summary": _ugreen_mem_summary(_pb_get(f, 5), _pb_get(f, 6)),
        "disks_summary": _ugreen_disks_summary(disks),
        # 新增：风扇（fan_speed 取最高转速供卡片显示）
        "fan_speed": max(fan_speeds) if fan_speeds else None,
        "fan_count": len(fans),
        "fans": fans,
        # 新增：网络（总量为各网卡求和）
        "net_send_rate": sum(n["send_rate"] or 0 for n in nets) if nets else None,
        "net_recv_rate": sum(n["recv_rate"] or 0 for n in nets) if nets else None,
        "nets": nets,
        # 新增：磁盘明细与汇总
        "disk_count": len(disks),
        "disk_temp_max": max(disk_temps) if disk_temps else None,
        "disk_used_percent_max": max(disk_used) if disk_used else None,
        "disk_read_rate": sum(d["read_rate"] or 0 for d in disks) if disks else None,
        "disk_write_rate": sum(d["write_rate"] or 0 for d in disks) if disks else None,
        "disks": disks,
        # 新增：存储卷读写速率
        "volume_read_rate": _pb_get(f, 10),
        "volume_write_rate": _pb_get(f, 11),
    }


def ugreen_stats():
    if not UGREEN_API_TOKEN:
        raise RuntimeError("UGREEN_API_TOKEN 未配置")
    return _ugreen_stats_token()


# ---------- 模块：iKuai ----------
IKUAI_URL = os.environ.get("IKUAI_URL", "http://192.168.1.1").rstrip("/")
IKUAI_API_TOKEN = os.environ.get("IKUAI_API_TOKEN", "")


def _ikuai_open(req):
    ctx = ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _ikuai_token_get(path):
    req = urllib.request.Request(IKUAI_URL + "/api/v4.0" + path, method="GET")
    req.add_header("Authorization", f"Bearer {IKUAI_API_TOKEN}")
    req.add_header("Accept", "application/json")
    body = _ikuai_open(req)
    if body.get("code") != 0:
        raise RuntimeError(f"iKuai API {path} error: {body.get('message') or body.get('code')}")
    return body.get("results") or {}


def _pct(v):
    try:
        return float(str(v).rstrip("%"))
    except (TypeError, ValueError):
        return 0.0


def ikuai_stats():
    if not IKUAI_API_TOKEN:
        raise RuntimeError("IKUAI_API_TOKEN 未配置")
    si = _ikuai_token_get("/monitoring/system").get("sysinfo") or {}
    online = None
    try:
        r = _ikuai_token_get("/monitoring/terminals")
        online = len(r.get("data") or r.get("list") or [])
    except Exception:
        pass
    cpu_list = [_pct(x) for x in (si.get("cpu") or [])]
    mem = si.get("memory") or {}
    stream = si.get("stream") or {}
    uptime = si.get("uptime")
    if isinstance(uptime, (int, float)):
        d, rem = divmod(int(uptime), 86400); h = rem // 3600
        uptime = f"{d}天{h}小时" if d else f"{h}小时"
    return {
        "cpu": round(sum(cpu_list) / len(cpu_list), 1) if cpu_list else None,
        "mem": _pct(mem.get("used")) if mem.get("used") is not None else None,
        "online_devices": online,
        "connect_num": int(stream.get("connect_num") or 0) or (
            int(stream.get("tcp_connect_num") or 0) + int(stream.get("udp_connect_num") or 0)),
        "upload_speed": int(stream.get("upload") or 0),
        "download_speed": int(stream.get("download") or 0),
        "uptime": uptime,
    }


# ---------- 通用 HTTP JSON ----------
def _http_json(url, headers=None, timeout=None):
    req = urllib.request.Request(url, method="GET")
    req.add_header("Accept", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    ctx = ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=timeout or TIMEOUT, context=ctx) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------- 模块：Proxmox VE ----------
PVE_URL = os.environ.get("PVE_URL", "https://192.168.1.2:8006").rstrip("/")
PVE_TOKEN = os.environ.get("PVE_TOKEN", "")
PVE_NODE = os.environ.get("PVE_NODE", "")


def _pve_get(path):
    return _http_json(PVE_URL + "/api2/json" + path,
                      {"Authorization": f"PVEAPIToken={PVE_TOKEN}"}).get("data")


def _collect_strings(obj, out=None):
    """递归收集状态 JSON 里所有字符串（传感器 mod 字段可能嵌套在 cpuinfo 等子对象里）。"""
    if out is None:
        out = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_strings(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect_strings(v, out)
    return out


def _normalize_sensor_text(text):
    text = html.unescape(text or "")
    # sensors_info 里 °C 常被 UTF-8 误读成 Â°C，先尝试整体修复再兜底替换
    if "Â" in text:
        try:
            text = text.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            text = text.replace("Â°C", "°C").replace("Â", "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    for a, b in [("\xa0", " "), ("：", ":"), ("，", ","), ("（", "("), ("）", ")"),
                 ("｜", "|"), ("℃", "°C")]:
        text = text.replace(a, b)
    return text


def _parse_sensors_text(text):
    """传感器 mod（pve_source 等脚本）把文本塞进节点状态字段，正则提取。

    覆盖格式：CPU 1: 20.0°C (核心…) | 主板: 27.8°C、模式/主频/功率、
    NVME 段（容量/寿命/温度/读写/通电）。各字段独立宽松匹配，
    容忍全角标点、HTML 实体、MHz 大小写。拿不到为 None，不编造。
    """
    out = {"cpu_temp": None, "board_temp": None, "cpu_freq": None,
           "cpu_freq_min": None, "cpu_freq_max": None, "cpu_power": None,
           "cpu_governor": None, "nvmes": []}
    text = _normalize_sensor_text(text)
    if not text.strip():
        return out
    m = re.search(r"CPU\s*1\s*:\s*\+?([\d.]+)\s*°C", text) or \
        re.search(r"Package id 0\s*:\s*\+?([\d.]+)", text) or \
        re.search(r"CPU\s*(?:温度|temp(?:erature)?)\s*[:：]?\s*\+?([\d.]+)\s*°C", text, re.I)
    if m:
        out["cpu_temp"] = _num(m.group(1))
    m = re.search(r"(?:主板|MB|System)\s*:\s*\+?([\d.]+)\s*°C", text)
    if m:
        out["board_temp"] = _num(m.group(1))
    m = re.search(r"模式\s*:\s*([A-Za-z][\w-]*)", text)
    if m:
        out["cpu_governor"] = m.group(1)
    m = re.search(r"实时\s*([\d.]+)\s*M[Hh]z", text) or \
        re.search(r"主频\s*:\s*(?:实时\s*)?([\d.]+)\s*M[Hh]z", text)
    if m:
        out["cpu_freq"] = _num(m.group(1))
    m = re.search(r"最小\s*([\d.]+)\s*M[Hh]z", text)
    if m:
        out["cpu_freq_min"] = _num(m.group(1))
    m = re.search(r"最大\s*([\d.]+)\s*M[Hh]z", text)
    if m:
        out["cpu_freq_max"] = _num(m.group(1))
    m = re.search(r"功率\s*:\s*([\d.]+)\s*W\b", text)
    if m:
        out["cpu_power"] = _num(m.group(1))
    for seg in re.split(r"NVME\s*\d+\s*[:：]?", text, flags=re.I)[1:]:
        nv = {"model": None, "size": None, "life_percent": None, "temp": None,
              "read_tb": None, "write_tb": None, "power_on_hours": None}
        m = re.search(r"^\s*([^|]+?)\s*\|\s*容量\s*:\s*([\d.]+\s*[GM]B)", seg)
        if m:
            nv["model"], nv["size"] = m.group(1).strip(), m.group(2)
        m = re.search(r"寿命\s*:\s*([\d.]+)\s*%", seg)
        if m:
            nv["life_percent"] = _num(m.group(1))
        m = re.search(r"已读\s*([\d.]+)\s*TB", seg)
        if m:
            nv["read_tb"] = _num(m.group(1))
        m = re.search(r"已写\s*([\d.]+)\s*TB", seg)
        if m:
            nv["write_tb"] = _num(m.group(1))
        m = re.search(r"温度\s*:\s*\+?([\d.]+)\s*°C", seg)
        if m:
            nv["temp"] = _num(m.group(1))
        m = re.search(r"累计\s*(\d+)\s*小时", seg)
        if m:
            nv["power_on_hours"] = int(m.group(1))
        if any(v is not None for v in nv.values()):
            out["nvmes"].append(nv)
    return out


def _parse_sensors_info(text):
    """解析 sensors_info（lm-sensors 原文，传感器脚本写入）。

    cpu_temp 取 coretemp 的 Package id 0，board_temp 取 acpitz 的 temp1，
    nvme_temps 按出现顺序收集 nvme-pci 的 Composite 温度。
    """
    out = {"cpu_temp": None, "board_temp": None, "nvme_temps": []}
    text = _normalize_sensor_text(text)
    if not text.strip():
        return out
    m = re.search(r"Package id 0\s*:\s*\+?([\d.]+)\s*°C", text)
    if m:
        out["cpu_temp"] = _num(m.group(1))
    m = re.search(r"acpitz[^\n]*\n(?:[^\n]*\n){0,3}?\s*temp1\s*:\s*\+?([\d.]+)\s*°C",
                  text) or re.search(r"temp1\s*:\s*\+?([\d.]+)\s*°C", text)
    if m:
        out["board_temp"] = _num(m.group(1))
    out["nvme_temps"] = [_num(v) for v in
                         re.findall(r"Composite\s*:\s*\+?([\d.]+)\s*°C", text)]
    return out


def _parse_nvme_status(text):
    """解析 nvme*_status（smartctl -a 原文）。

    Model Number / Temperature: N Celsius / Percentage Used: N%
    （寿命 = 100 - 已用）/ Data Units Read|Written: n [x TB] /
    Power On Hours / Total NVM Capacity。拿不到为 None，不编造。
    """
    nv = {"model": None, "size": None, "life_percent": None, "temp": None,
          "read_tb": None, "write_tb": None, "power_on_hours": None}
    text = _normalize_sensor_text(text)
    m = re.search(r"Model Number\s*:\s*(.+)", text)
    if m:
        nv["model"] = m.group(1).strip()
    m = re.search(r"Total NVM Capacity\s*:\s*[\d,]+\s*\[([\d.]+)\s*([GM]B)\]", text)
    if m:
        nv["size"] = f"{m.group(1)}{m.group(2)}"
    m = re.search(r"Temperature\s*:\s*([\d.]+)\s*Celsius", text)
    if m:
        nv["temp"] = _num(m.group(1))
    m = re.search(r"Percentage Used\s*:\s*([\d.]+)\s*%", text)
    if m:
        used = _num(m.group(1))
        nv["life_percent"] = round(100 - used, 1) if used is not None else None
    for key, label in [("read_tb", "Read"), ("write_tb", "Written")]:
        m = re.search(rf"Data Units {label}\s*:\s*[\d,]+\s*\[([\d.]+)\s*TB\]", text)
        if m:
            nv[key] = _num(m.group(1))
    m = re.search(r"Power On Hours\s*:\s*([\d,]+)", text)
    if m:
        nv["power_on_hours"] = int(m.group(1).replace(",", ""))
    return nv


def _find_cpu_power(status):
    """递归找功率：键名含 power 的数值/带 W 字符串，或 sensors_info 的
    power1: N W（RAPL）。原始数据没有就返回 None，不编造。"""
    found = []

    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if "power" in str(k).lower() and isinstance(v, (int, float)):
                    found.append(float(v))
                elif "power" in str(k).lower() and isinstance(v, str):
                    m = re.search(r"([\d.]+)\s*W\b", v)
                    if m:
                        found.append(_num(m.group(1)))
                walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v)

    walk(status)
    if found:
        return found[0]
    text = _normalize_sensor_text("\n".join(_collect_strings(status)))
    m = re.search(r"power\d*\s*:\s*([\d.]+)\s*W\b", text) or \
        re.search(r"功率\s*:\s*([\d.]+)\s*W\b", text)
    return _num(m.group(1)) if m else None


def proxmox_stats():
    if not PVE_TOKEN:
        raise RuntimeError("PVE_TOKEN 未配置")
    resources = _pve_get("/cluster/resources") or []
    nodes = [r for r in resources if r.get("type") == "node"]
    node = None
    for n in nodes:
        if PVE_NODE and n.get("node") == PVE_NODE:
            node = n
            break
        if not PVE_NODE and n.get("status") == "online":
            node = n
            break
    if node is None and nodes:
        node = nodes[0]
    if node is None:
        raise RuntimeError("PVE 无节点数据，检查令牌权限")
    name = node.get("node")
    status = _pve_get(f"/nodes/{name}/status") or {}
    mem = status.get("memory") or {}
    rootfs = status.get("rootfs") or {}
    swap = status.get("swap") or {}
    load = status.get("loadavg") or []
    guests = [r for r in resources if r.get("node") == name]
    vms = [g for g in guests if g.get("type") == "qemu"]
    lxcs = [g for g in guests if g.get("type") == "lxc"]
    # 传感器脚本真实结构优先：cpuinfo.mhz 主频、sensors_info 温度、
    # nvme*_status smartctl 原文；旧版中文文本格式作兜底合并
    sensor_text = "\n".join(_collect_strings(status))
    sensors = _parse_sensors_text(sensor_text)
    cpuinfo = status.get("cpuinfo") or {}
    if _num(cpuinfo.get("mhz")) is not None:
        sensors["cpu_freq"] = _num(cpuinfo.get("mhz"))
    info = _parse_sensors_info(status.get("sensors_info") or "")
    if info["cpu_temp"] is not None:
        sensors["cpu_temp"] = info["cpu_temp"]
    if info["board_temp"] is not None:
        sensors["board_temp"] = info["board_temp"]
    nvme_keys = sorted(k for k in status
                       if re.fullmatch(r"nvme\d+_status", str(k)))
    if nvme_keys:
        nvmes = [_parse_nvme_status(status[k] or "") for k in nvme_keys]
        for i, nv in enumerate(nvmes):
            if nv["temp"] is None and i < len(info["nvme_temps"]):
                nv["temp"] = info["nvme_temps"][i]
        sensors["nvmes"] = [n for n in nvmes
                            if any(v is not None for v in n.values())]
    if sensors["cpu_power"] is None:
        sensors["cpu_power"] = _find_cpu_power(status)
    uptime = status.get("uptime") or node.get("uptime")
    return {
        "node": name,
        "status": node.get("status"),
        "cpu": round((status.get("cpu") or node.get("cpu") or 0) * 100, 1),
        "cpu_cores": (status.get("cpuinfo") or {}).get("cpus") or node.get("maxcpu"),
        "mem": round(mem["used"] / mem["total"] * 100, 1) if mem.get("total") else None,
        "mem_used": mem.get("used"), "mem_total": mem.get("total"),
        "swap": round(swap["used"] / swap["total"] * 100, 1) if swap.get("total") else None,
        "rootfs": round(rootfs["used"] / rootfs["total"] * 100, 1) if rootfs.get("total") else None,
        "rootfs_used": rootfs.get("used"), "rootfs_total": rootfs.get("total"),
        "load1": _num(load[0]) if len(load) > 0 else None,
        "load5": _num(load[1]) if len(load) > 1 else None,
        "load15": _num(load[2]) if len(load) > 2 else None,
        "uptime": uptime,
        "uptime_days": round(uptime / 86400, 1) if uptime else None,
        "vms": len(vms), "vms_running": sum(1 for g in vms if g.get("status") == "running"),
        "lxc": len(lxcs), "lxc_running": sum(1 for g in lxcs if g.get("status") == "running"),
        "pve_version": status.get("pveversion"),
        **sensors,
        "nvme_temp_max": max([n["temp"] for n in sensors["nvmes"] if n["temp"] is not None], default=None),
    }



_SENSITIVE_KEY = re.compile(r"token|password|passwd|secret|api[_-]?key", re.I)


def _scrub(obj):
    if isinstance(obj, dict):
        return {k: ("<redacted>" if _SENSITIVE_KEY.search(str(k)) else _scrub(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    return obj


def proxmox_raw():
    """调试：透传节点状态原始 JSON（脱敏），对照传感器 mod 真实字段格式。"""
    if not PVE_TOKEN:
        raise RuntimeError("PVE_TOKEN 未配置")
    resources = _pve_get("/cluster/resources") or []
    nodes = [r for r in resources if r.get("type") == "node"]
    node = None
    for n in nodes:
        if PVE_NODE and n.get("node") == PVE_NODE:
            node = n
            break
        if not PVE_NODE and n.get("status") == "online":
            node = n
            break
    if node is None and nodes:
        node = nodes[0]
    if node is None:
        raise RuntimeError("PVE 无节点数据，检查令牌权限")
    name = node.get("node")
    status = _pve_get(f"/nodes/{name}/status") or {}
    return {"node": name, "status": _scrub(status),
            "sensor_text": _normalize_sensor_text("\n".join(_collect_strings(status)))}


# ---------- 模块：Portainer ----------
PORTAINER_URL = os.environ.get("PORTAINER_URL", "http://192.168.1.8:9000").rstrip("/")
PORTAINER_API_KEY = os.environ.get("PORTAINER_API_KEY", "")
PORTAINER_ENV = os.environ.get("PORTAINER_ENV", "1")


def portainer_stats():
    if not PORTAINER_API_KEY:
        raise RuntimeError("PORTAINER_API_KEY 未配置")
    headers = {"X-API-Key": PORTAINER_API_KEY}
    base = f"{PORTAINER_URL}/api/endpoints/{PORTAINER_ENV}/docker"
    containers = _http_json(base + "/containers/json?all=1", headers)
    images = _http_json(base + "/images/json", headers)
    volumes = (_http_json(base + "/volumes", headers) or {}).get("Volumes") or []
    networks = _http_json(base + "/networks", headers)
    running = sum(1 for c in containers if c.get("State") == "running")
    return {
        "running": running,
        "stopped": len(containers) - running,
        "total": len(containers),
        "running_percent": round(running / len(containers) * 100) if containers else None,
        "images": len(images),
        "volumes": len(volumes),
        "networks": len(networks),
    }


# ---------- 模块：PeaNUT ----------
PEANUT_URL = os.environ.get("PEANUT_URL", "http://192.168.1.10:5380").rstrip("/")
PEANUT_UPS = os.environ.get("PEANUT_UPS", "ups0")
PEANUT_USERNAME = os.environ.get("PEANUT_USERNAME", "")
PEANUT_PASSWORD = os.environ.get("PEANUT_PASSWORD", "")


def _peanut_headers():
    headers = {}
    if PEANUT_USERNAME:
        cred = base64.b64encode(f"{PEANUT_USERNAME}:{PEANUT_PASSWORD}".encode()).decode()
        headers["Authorization"] = f"Basic {cred}"
    return headers


def _peanut_fetch():
    return _http_json(f"{PEANUT_URL}/api/v1/devices/{PEANUT_UPS}",
                      _peanut_headers()) or {}


def _peanut_fetch_vars():
    """全部变量表 /vars；部分 PeaNUT 版本 /devices 只给子集，电压等
    变量只在 /vars 里。老版本无此接口时返回空，不报错。"""
    try:
        return _http_json(f"{PEANUT_URL}/api/v1/devices/{PEANUT_UPS}/vars",
                          _peanut_headers()) or {}
    except Exception:
        return {}


def _peanut_vars(data):
    """把 PeaNUT 原始返回摊平成 {规范化变量名: 原始值}。

    容错真实设备的各种写法：键名点/下划线/大小写混用、值是
    {"value": ...} 嵌套、变量表嵌在 vars/data/device 子对象里。
    规范化：小写、下划线换点。顶层优先，子对象不覆盖已有键。
    """
    out = {}

    def put(key, value):
        name = str(key).strip().lower().replace("_", ".")
        if name and name not in out:
            out[name] = value

    def walk(obj, depth):
        if depth > 3 or not isinstance(obj, dict):
            return
        for key, value in obj.items():
            if isinstance(value, dict) and "value" in value:
                put(key, value["value"])
            elif isinstance(value, dict):
                walk(value, depth + 1)
            else:
                put(key, value)

    walk(data, 0)
    return out


def _peanut_num(vars_, *names):
    """按候选变量名依次取数；值带单位（如 "220.0 V"）时提取首个数字。"""
    for name in names:
        value = vars_.get(name)
        if isinstance(value, dict):
            value = value.get("value")
        num = _num(value)
        if num is None and isinstance(value, str):
            match = re.search(r"-?\d+(?:\.\d+)?", value)
            num = _num(match.group(0)) if match else None
        if num is not None:
            return num
    return None


def peanut_stats():
    vars_ = _peanut_vars(_peanut_fetch())
    if _peanut_num(vars_, "input.voltage") is None or \
            _peanut_num(vars_, "battery.voltage") is None:
        for key, value in _peanut_vars(_peanut_fetch_vars()).items():
            vars_.setdefault(key, value)
    status = str(vars_.get("ups.status") or "")
    runtime = _peanut_num(vars_, "battery.runtime", "battery.runtime.low")
    return {
        "battery_charge": _peanut_num(vars_, "battery.charge"),
        "battery_runtime": int(runtime) if runtime is not None else None,
        "battery_runtime_min": round(runtime / 60) if runtime is not None else None,
        "battery_voltage": _peanut_num(vars_, "battery.voltage"),
        "battery_voltage_nominal": _peanut_num(vars_, "battery.voltage.nominal"),
        "ups_load": _peanut_num(vars_, "ups.load"),
        "ups_status": status,
        "online": status.startswith("OL"),
        "input_voltage": _peanut_num(vars_, "input.voltage"),
        "input_voltage_nominal": _peanut_num(vars_, "input.voltage.nominal"),
        "input_frequency": _peanut_num(vars_, "input.frequency"),
        "output_voltage": _peanut_num(vars_, "output.voltage"),
        "output_frequency": _peanut_num(vars_, "output.frequency"),
        "ups_power": _peanut_num(vars_, "ups.power", "ups.realpower"),
        "ups_temperature": _peanut_num(vars_, "ups.temperature", "battery.temperature",
                                       "ambient.temperature"),
        "model": vars_.get("ups.model") or vars_.get("device.model"),
    }


def peanut_raw():
    """调试：透传 PeaNUT 原始 JSON（脱敏），对照设备真实变量名。"""
    return {"ups": PEANUT_UPS, "device": _scrub(_peanut_fetch()),
            "vars": _scrub(_peanut_fetch_vars())}



# ---------- MoviePilot 订阅播出聚合（替代 mp-subscribe-air） ----------
# Homepage customapi 地址写死，无法按订阅动态拼 tmdb_id；hub 服务端
# 聚合：订阅列表 -> 电视剧逐部拉季排期 / 电影拉媒体详情 -> 合并数组。
# 返回字段与 mp-subscribe-air 完全一致，Homepage 前端无需改。
MP_URL = os.environ.get("MP_URL", "http://192.168.1.10:3000").rstrip("/")
MP_API_KEY = os.environ.get("MP_API_KEY", "")
MP_CACHE_TTL = int(os.environ.get("MP_CACHE_TTL", "600"))
_mp_cache = {"at": 0.0, "data": None}
_mp_cache_lock = threading.Lock()


def _mp_get(path, query=None):
    url = MP_URL + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={
        "X-API-KEY": MP_API_KEY, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _mp_unwrap_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in ("list", "data", "items"):
                if isinstance(data.get(key), list):
                    return data[key]
        for key in ("list", "items"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return None


def _mp_unwrap_obj(payload):
    if isinstance(payload, dict):
        data = payload.get("data")
        return data if isinstance(data, dict) else payload
    return None


def _mp_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _mp_target_episode(sub):
    """目标集 = 首个缺集；note 为已收集集号列表时取范围内首个空槽。"""
    total = _mp_int(sub.get("total_episode"))
    completed = _mp_int(sub.get("completed_episode"))
    start = max(_mp_int(sub.get("start_episode"), 1), 1)
    note = sub.get("note")
    if isinstance(note, list) and note and all(
            isinstance(n, int) or (isinstance(n, str) and n.isdigit())
            for n in note):
        collected = {int(n) for n in note}
        upper = total if total > 0 else (max(collected) + 1)
        for ep in range(max(start, completed + 1), upper + 1):
            if ep not in collected:
                return ep
        return None
    ep = completed + 1
    return None if total > 0 and ep > total else ep


def _mp_aggregate_one(sub):
    media_id = str(sub.get("media_id") or sub.get("tmdbid")
                   or sub.get("tmdb_id") or "")
    stype = str(sub.get("type") or "")
    season = _mp_int(sub.get("season"), 1) or 1
    total = _mp_int(sub.get("total_episode"))
    completed = _mp_int(sub.get("completed_episode"))
    lack = sub.get("lack_episode")
    lack = _mp_int(lack) if lack is not None else max(total - completed, 0)
    item = {"media_id": media_id,
            "name": sub.get("name") or sub.get("title") or "",
            "type": stype,
            "season": season if stype == "电视剧" else None,
            "next_episode": None, "next_air_date": None,
            "release_date": None}
    if not media_id:
        return item
    try:
        if stype == "电视剧":
            if lack <= 0:
                return item
            ep = _mp_target_episode(sub)
            item["next_episode"] = ep
            if ep is None:
                return item
            payload = _mp_get("/api/v1/tmdb/{}/{}".format(
                urllib.parse.quote(media_id, safe=""), season))
            for e in _mp_unwrap_list(payload) or []:
                if isinstance(e, dict) and _mp_int(
                        e.get("episode_number"), -1) == ep:
                    air = e.get("air_date")
                    item["next_air_date"] = str(air)[:10] if air else None
                    break
        elif stype == "电影":
            payload = _mp_get(
                "/api/v1/media/" + urllib.parse.quote(media_id, safe=""),
                query={"media_source": sub.get("media_source")
                       or "themoviedb", "type_name": "电影"})
            detail = _mp_unwrap_obj(payload) or {}
            release = detail.get("release_date")
            item["release_date"] = str(release)[:10] if release else None
    except Exception as exc:  # 单部失败只让本部日期为空
        log(f"mp aggregate failed for {item['name']!r} ({media_id}): {exc}")
    return item


def mp_subscribe_air():
    if not MP_API_KEY:
        raise RuntimeError("MP_API_KEY 未填")
    now = time.time()
    with _mp_cache_lock:
        if _mp_cache["data"] is not None and now - _mp_cache["at"] < MP_CACHE_TTL:
            return _mp_cache["data"]
    try:
        subs = _mp_unwrap_list(_mp_get("/api/v1/subscribe/list"))
        if subs is None:
            raise ValueError("subscribe/list 返回形状无法识别")
        subs = [s for s in subs if isinstance(s, dict)]
        if subs:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(8, len(subs))) as pool:
                data = list(pool.map(_mp_aggregate_one, subs))
        else:
            data = []
    except Exception:
        with _mp_cache_lock:
            if _mp_cache["data"] is not None:
                log("mp upstream failed, serving stale cache")
                return _mp_cache["data"]
        raise
    with _mp_cache_lock:
        _mp_cache["at"] = time.time()
        _mp_cache["data"] = data
    return data



# ---------- LoL B站合集/回放/直播聚合 ----------
# 数据源：哔哩哔哩英雄联盟赛事官方号（mid 可配）的合集/系列列表。
# 合集随赛程更新，标题格式统一如「【2026全球总决赛】11月6日 DK vs BLG」
# 「【2026LPL第三赛段】9月13日 BLG vs AL」，hub 解析出联赛/年/月/日/两队，
# Homepage 前端按联赛+日期+队名 code 匹配赛程行：
# 已完赛 -> 回放视频，未开赛 -> 该联赛最新合集，直播中 -> 直播间。
# LPL 自 2025 年起每年三个赛段（第一/第二/第三），合集也按赛段分开建，
# 取数不能只取最近两个、更不能按视频总数排序（新赛段刚开视频少，
# 总数排序会把上一赛段误认成最新）。规则见 _lol_pick_collections：
# 最新年份三赛段全取 + 无年份的跨年复用合集（如「LPL第三赛段」一个
# 合集装了 2025+2026 两年第三赛段）+ 上一年最高赛段做跨年过渡；
# 最新合集按 (年份, 赛段序号) 识别，复用合集的年份以稿件标题为准。
# B站接口有限流（429/-352），取数按赛程走（_lol_fetch_mode），不全天
# 高频查：直播只在比赛时间查（缓存 60 秒）；比赛日及回放还没出的
# 72 小时内合集/回放缓存 30 分钟（回放不是赛后马上出，要留补查窗，
# 全部回放都到齐就提前停）；无比赛合集缓存 12 小时、不查直播。
# 赛程读 LoL 官方接口（与 Homepage LoL widget 同源同 key，key 经
# LOL_ESPORTS_API_KEY 填入、不写死在代码里）；未填 key 或赛程接口
# 失败时退回旧行为（全天 30 分钟/60 秒），不让功能先坏掉。
# 合集稿件增量取数：每次刷新先拉合集列表（4 页），逐合集比对
# 稿件总数（total），没变化的合集直接用上次解析的回放、不再拉
# 稿件页，只有总数变化/新合集才拉它自己的稿件。实测全量一次
# 23 个请求（列表 4 + 稿件 19 页），增量无变化时只剩列表 4 个，
# 比赛日 30 分钟一刷也不再把往年旧合集全量重拉，少招限流。
# 任一上游失败时降级：有旧缓存回旧缓存，没有也返回合集页/直播间
# 兜底链接，不让整卡报错。
LOL_BILI_MID = os.environ.get("LOL_BILI_MID", "50329118").strip() or "50329118"
LOL_BILI_CACHE_TTL = int(os.environ.get("LOL_BILI_CACHE_TTL", "1800"))
LOL_BILI_IDLE_TTL = int(os.environ.get("LOL_BILI_IDLE_TTL", "43200"))
LOL_BILI_LIVE_TTL = 60
LOL_ESPORTS_API_KEY = os.environ.get("LOL_ESPORTS_API_KEY", "").strip()
# Homepage LoL 卡五个 widget 的 leagueId（LPL/FST/Worlds/MSI/EWC）
_LOL_LEAGUE_IDS = {
    "LPL": "98767991314006698",
    "Worlds": "98767975604431411",
    "MSI": "98767991325878492",
    "EWC": "116838530616006090",
    "FST": "113464388705111224",  # 全球先锋赛 First Stand
}
_lol_cache = {"at": 0.0, "data": None}
_lol_live_cache = {"at": 0.0, "data": None}
_lol_schedule_cache = {"at": 0.0, "ttl": 0, "events": None}
# 增量取数缓存：(kind, 合集 id) -> {"total": 上次稿件总数,
# "name": 上次合集名, "videos": 上次解析出的回放}
_lol_archive_cache = {}
_lol_lock = threading.Lock()
_BILI_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
_bili_cookie_cache = {"value": ""}


def _bili_cookie():
    """合集稿件接口匿名直连会被风控 -352，带 buvid3/4 后正常（实测）。"""
    if _bili_cookie_cache["value"]:
        return _bili_cookie_cache["value"]
    try:
        req = urllib.request.Request(
            "https://api.bilibili.com/x/frontend/finger/spi",
            headers={"User-Agent": _BILI_UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = (json.loads(resp.read().decode("utf-8")) or {}).get("data") or {}
        if data.get("b_3"):
            _bili_cookie_cache["value"] = (
                f"buvid3={data['b_3']}; buvid4={data.get('b_4', '')}")
    except Exception as exc:
        log(f"bilibili buvid failed: {exc}")
    return _bili_cookie_cache["value"]


def _bili_get(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "User-Agent": _BILI_UA,
        "Referer": f"https://space.bilibili.com/{LOL_BILI_MID}/lists",
        "Accept": "application/json, text/plain, */*",
    }
    cookie = _bili_cookie()
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("code") != 0:
        code = payload.get("code") if isinstance(payload, dict) else "?"
        msg = payload.get("message") if isinstance(payload, dict) else ""
        raise RuntimeError(f"bilibili api code={code} {msg}".strip())
    return payload.get("data") or {}


def _lol_league_of(name):
    """合集名 -> Homepage 联赛名；非 LoL 项目（王者/VCT 等）返回 None。

    全球先锋赛（FST）Homepage 显示，认；「合集·英雄联盟S16」
    是全球总决赛的赛季合集（与「2026全球总决赛」系列并存且稿件
    更全，实测多一场回放），按 Worlds 认。
    """
    text = str(name or "")
    upper = text.upper()
    if any(k in text for k in ("王者荣耀", "无畏契约", "解说", "二路",
                               "采访", "专访")):
        return None
    if "VCT" in upper or "PUBG" in upper:
        return None
    if "LPL" in upper:
        return "LPL"
    if "全球总决赛" in text or "WORLDS" in upper or \
            re.search(r"英雄联盟\s*S(1\d|2\d)(?![0-9])", text, re.IGNORECASE):
        return "Worlds"
    if "MSI" in upper or "季中冠军赛" in text:
        return "MSI"
    if "EWC" in upper or "电竞世界杯" in text:
        return "EWC"
    if "全球先锋赛" in text or "FST" in upper or "FIRST STAND" in upper:
        return "FST"
    return None


def _lol_year_of(text):
    text = str(text or "")
    m = re.search(r"(20\d{2})", text)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:(?<![A-Za-z0-9])|(?<=LPL))S(1\d|2\d)(?![0-9])",
                  text, re.IGNORECASE)
    if m:  # S15=2025、S16=2026；「LPLS15资格赛」也认
        return 2010 + int(m.group(1))
    # 两位年份只认紧贴赛事名的写法（26LPL第一赛段 / 26全球先锋赛），
    # 不能把标题里「9月27日」的 27 误认成 2027 年
    m = re.search(r"(?<![0-9])(2\d)(?=(?:LPL|全球|MSI|EWC|FST))",
                  text, re.IGNORECASE)
    if m:
        return 2000 + int(m.group(1))
    return 0


_LOL_SPLIT_CN = {"一": 1, "二": 2, "三": 3, "四": 4}


def _lol_split_of(text):
    """合集名/标题 -> LPL 赛段序号；非赛段合集（全明星/采访等）返回 0。

    2025 年起每年三赛段：第一/第二/第三赛段 -> 1/2/3；
    2025 年前春/夏两季：春季赛 -> 1、夏季赛 -> 2，只作排序兜底。
    """
    text = str(text or "")
    m = re.search(r"第([一二三四1-4])赛段", text)
    if m:
        return _LOL_SPLIT_CN.get(m.group(1)) or int(m.group(1))
    m = re.search(r"split\s*([1-4])", text, re.IGNORECASE)
    if m:
        return int(m.group(1))
    if "春季赛" in text:
        return 1
    if "夏季赛" in text:
        return 2
    return 0


def _lol_collection_url(kind, cid):
    return (f"https://space.bilibili.com/{LOL_BILI_MID}/lists/{cid}"
            f"?type={kind}")


def _lol_pick_collections(items):
    """从全部合集里挑要拉稿件的，返回按联赛分组、最新在前的列表。

    LPL（每年三赛段，合集按赛段分开）：
      - 最新年份的全部赛段合集全取（一/二/三赛段一个不漏）；
      - 无年份的赛段合集必取：官方把「LPL第三赛段」跨年复用，
        一个合集里装着上一年和今年的第三赛段，名字里没有年份；
      - 上一年的最高赛段合集取一个，跨年过渡时 Homepage 还在显示
        上一年末段比赛也能匹配到回放；
      - 非赛段合集（全明星赛后采访等 split=0）不取。
    其余联赛（FST/Worlds/MSI/EWC 每年一届、按年建合集、无跨年复用）：
    最新年与上一年全部合集全取——同年可能赛季合集与系列并存且
    稿件不完全重叠（实测 2026 全球总决赛系列漏一场、只在
    「英雄联盟S16」赛季合集里），重复回放按 bvid 去重；
    无年份的旧通用合集（「全球总决赛」「MSI季中冠军赛」，
    稿件标题是旧格式解析不出比赛）不取。EWC 官方号目前只有
    2026 合集、没有 2025 的，取到几个算几个。
    排序一律按 (年份, 赛段)，视频总数只作同年同赛段重复合集的
    tiebreak——新赛段刚开视频少，按总数排会误认最新合集。
    """
    seen = set()
    uniq = []
    for c in items:  # 合集列表分页偶有重复条目
        key = (c["kind"], c["id"])
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    picked = []
    for league in ("LPL", "FST", "Worlds", "MSI", "EWC"):
        mine = [c for c in uniq if c["league"] == league]
        if league == "LPL":
            splits = [c for c in mine if c["split"] > 0]
            if not splits:  # 命名全变了的兜底：退回按年份取最近两个
                picked.extend(sorted(
                    mine, key=lambda c: (c["year"], c["total"]),
                    reverse=True)[:2])
                continue
            max_year = max((c["year"] for c in splits), default=0)
            chosen = [c for c in splits
                      if c["year"] == max_year or c["year"] == 0]
            prev = [c for c in splits if c["year"] == max_year - 1]
            if prev:
                top_split = max(c["split"] for c in prev)
                chosen.extend(c for c in prev if c["split"] == top_split)
            # 无年份复用合集排序时暂按最新年份，真实年份拉完稿件后
            # 由 _lol_latest_collection 按标题年份校正
            chosen.sort(key=lambda c: (c["year"] or max_year, c["split"],
                                       c["total"]), reverse=True)
            picked.extend(chosen)
        else:
            yeared = [c for c in mine if c["year"] > 0]
            if yeared:
                max_year = max(c["year"] for c in yeared)
                chosen = [c for c in yeared if c["year"] >= max_year - 1]
            else:  # 命名全变了的兜底
                chosen = sorted(mine, key=lambda c: c["total"],
                                reverse=True)[:2]
            picked.extend(sorted(
                chosen, key=lambda c: (c["year"], c["total"]),
                reverse=True))
    return picked


def _lol_latest_collection(cols_with_videos):
    """一个联赛的 [(合集, 该合集解析出的回放)] -> 最新合集信息。

    最新按 (年份, 赛段) 判，不看视频总数。合集名带年份时以名字
    为准（新赛段合集刚建、还没有回放也要认它）；无年份的跨年
    复用合集以稿件标题里的最大 (年份, 赛段) 为准，避免年初把
    还装着上一年第三赛段的复用合集误认成今年最新。
    """
    best = None
    for col, videos in cols_with_videos:
        year, split = col["year"], col["split"]
        if not year and videos:
            year, split = max((v["year"], v["split"]) for v in videos)
        key = (year, split, col["total"])
        if best is None or key > best[0]:
            best = (key, col, year, split)
    if best is None:
        return None
    _, col, year, split = best
    return {"name": col["name"], "url": col["url"], "year": year,
            "split": split, "total": col["total"]}


def _lol_fetch_collections():
    """拉官方号全部合集/系列，按 _lol_pick_collections 挑要拉稿件的。"""
    items = []
    for page in range(1, 11):
        data = _bili_get(
            "https://api.bilibili.com/x/polymer/web-space/seasons_series_list",
            {"mid": LOL_BILI_MID, "page_num": page, "page_size": 20})
        lists = data.get("items_lists") or {}
        seasons = lists.get("seasons_list") or []
        series = lists.get("series_list") or []
        for kind, group in (("season", seasons), ("series", series)):
            for it in group:
                meta = (it or {}).get("meta") or {}
                cid = meta.get("season_id") or meta.get("series_id")
                name = meta.get("name") or ""
                league = _lol_league_of(name)
                if not cid or not league:
                    continue
                # 没写年份的不猜年份：「LPL第三赛段」是跨年复用合集，
                # 真实年份拉完稿件后按标题判（见 _lol_latest_collection）
                items.append({
                    "league": league, "kind": kind, "id": cid, "name": name,
                    "year": _lol_year_of(name),
                    "split": _lol_split_of(name) if league == "LPL" else 0,
                    "total": _mp_int(meta.get("total")),
                    "url": _lol_collection_url(kind, cid),
                })
        total = _mp_int(lists.get("seasons_total")) + \
            _mp_int(lists.get("series_total"))
        if not seasons and not series:
            break
        if total and page * 20 >= total:
            break
        time.sleep(0.3)
    return _lol_pick_collections(items)


def _lol_fetch_archives(col):
    """拉一个合集/系列的全部稿件（上限 5 页 x 100，够一个赛季）。"""
    archives = []
    for page in range(1, 6):
        if col["kind"] == "season":
            data = _bili_get(
                "https://api.bilibili.com/x/polymer/web-space/"
                "seasons_archives_list",
                {"mid": LOL_BILI_MID, "season_id": col["id"],
                 "sort_reverse": "false", "page_num": page,
                 "page_size": 100})
        else:
            data = _bili_get(
                "https://api.bilibili.com/x/series/archives",
                {"mid": LOL_BILI_MID, "series_id": col["id"],
                 "only_normal": "true", "sort": "desc",
                 "pn": page, "ps": 100})
        batch = data.get("archives") or []
        archives.extend(b for b in batch if isinstance(b, dict))
        page_info = data.get("page") or {}
        total = _mp_int(page_info.get("total")) or col["total"]
        if not batch or (total and len(archives) >= total):
            break
        time.sleep(0.3)
    return archives


_LOL_TITLE_RE = re.compile(
    r"【[^】]*】\s*(\d{1,2})月(\d{1,2})日\s*"
    r"([A-Za-z0-9][A-Za-z0-9.\-]*)\s+vs\.?\s+"
    r"([A-Za-z0-9][A-Za-z0-9.\-]*)", re.IGNORECASE)


def _lol_parse_videos(col, archives):
    videos = []
    for arc in archives:
        title = str(arc.get("title") or "")
        if any(k in title for k in ("二路", "解说合集", "集锦", "宣传片")):
            continue
        m = _LOL_TITLE_RE.search(title)
        bvid = arc.get("bvid")
        if not m or not bvid:
            continue
        videos.append({
            "league": col["league"],
            "year": _lol_year_of(title) or col["year"],
            "split": _lol_split_of(title) or col["split"],
            "month": int(m.group(1)), "day": int(m.group(2)),
            "teams": [m.group(3).upper(), m.group(4).upper()],
            "title": title, "bvid": bvid,
            "url": f"https://www.bilibili.com/video/{bvid}",
        })
    return videos


def _lol_parse_time(text):
    try:
        return datetime.fromisoformat(
            str(text or "").replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return 0.0


def _lol_schedule_events():
    """读 LoL 官方赛程（五联赛），返回事件列表；无 key/失败返回 None。

    赛程本身也缓存：临近比赛（24 小时内有赛或正在打）5 分钟一刷
    及时感知开赛/完赛；无比赛 6 小时一刷，休赛期几乎不取。
    """
    if not LOL_ESPORTS_API_KEY:
        return None
    now = time.time()
    with _lol_lock:
        if _lol_schedule_cache["events"] is not None and \
                now - _lol_schedule_cache["at"] < _lol_schedule_cache["ttl"]:
            return _lol_schedule_cache["events"]
    events = []
    try:
        for league, league_id in _LOL_LEAGUE_IDS.items():
            req = urllib.request.Request(
                "https://esports-api.lolesports.com/persisted/gw/"
                f"getSchedule?hl=zh-CN&leagueId={league_id}",
                headers={"x-api-key": LOL_ESPORTS_API_KEY,
                         "User-Agent": _BILI_UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            for ev in (((payload.get("data") or {}).get("schedule") or {})
                       .get("events") or []):
                if not isinstance(ev, dict):
                    continue
                teams = [str((t or {}).get("code") or "").upper()
                         for t in ((ev.get("match") or {}).get("teams")
                                   or [])]
                events.append({
                    "league": league,
                    "start": _lol_parse_time(ev.get("startTime")),
                    "state": str(ev.get("state") or ""),
                    "teams": [t for t in teams if t],
                })
    except Exception as exc:
        log(f"lol schedule failed: {exc}")
        with _lol_lock:
            return _lol_schedule_cache["events"]  # 旧赛程也比没有强
    near = any(ev["start"] and now - 86400 <= ev["start"] <= now + 86400
               for ev in events)
    with _lol_lock:
        _lol_schedule_cache["at"] = now
        _lol_schedule_cache["ttl"] = 300 if near else 21600
        _lol_schedule_cache["events"] = events
    return events


def _lol_norm_code(code):
    code = re.sub(r"[^A-Z0-9]", "", str(code or "").upper())
    return "AL" if code == "AGAL" else code  # B站标题 AG.AL = 赛程 AL


def _lol_fetch_mode(events, videos, now=None):
    """按赛程判取数模式，返回 (mode, 合集缓存秒数, 是否查直播)。

    live     比赛时间（开赛前 15 分钟到完赛，含 inProgress）：
             合集 30 分钟，直播 60 秒查。
    matchday 今天有赛 / 6 小时内开赛 / 近 72 小时完赛但回放还没出：
             合集 30 分钟补回放，不查直播（还没到比赛时间）。
             回放全部到齐且今天无赛 -> 直接 idle，不等满 72 小时。
    idle     无比赛：合集 12 小时，不查直播。
    fallback 无赛程（未填 key/接口失败）：旧行为全天 30 分钟/60 秒。
    日期按北京时间（UTC+8）判「今天」，与 Homepage 显示一致。
    """
    if events is None:
        return ("fallback", LOL_BILI_CACHE_TTL, True)
    now = time.time() if now is None else now
    today = datetime.fromtimestamp(
        now, timezone(timedelta(hours=8))).date()
    have = {(v["league"], v["year"], v["month"], v["day"],
             "-".join(sorted(_lol_norm_code(c) for c in v["teams"])))
            for v in (videos or [])}
    live = matchday = False
    for ev in events:
        start, state = ev["start"], ev["state"]
        if not start:
            continue
        if state == "inProgress" or \
                (state != "completed" and start - 900 <= now <= start + 21600):
            live = True
        ev_day = datetime.fromtimestamp(
            start, timezone(timedelta(hours=8))).date()
        if ev_day == today or now <= start <= now + 21600:
            matchday = True
        elif state == "completed" and now - 259200 <= start < now:
            # 近 72 小时完赛：回放没出就继续 30 分钟补查，出了就不等
            key = (ev["league"], ev_day.year, ev_day.month, ev_day.day,
                   "-".join(sorted(_lol_norm_code(c)
                                   for c in ev["teams"])))
            if len(ev["teams"]) == 2 and key not in have:
                matchday = True
    if live:
        return ("live", LOL_BILI_CACHE_TTL, True)
    if matchday:
        return ("matchday", LOL_BILI_CACHE_TTL, False)
    return ("idle", LOL_BILI_IDLE_TTL, False)


def _lol_live():
    """直播状态单独短缓存；失败时回旧值或默认 6 号直播间兜底。"""
    now = time.time()
    with _lol_lock:
        if _lol_live_cache["data"] is not None and \
                now - _lol_live_cache["at"] < LOL_BILI_LIVE_TTL:
            return _lol_live_cache["data"]
    room_id = os.environ.get("LOL_BILI_LIVE_ROOM", "6").strip() or "6"
    fallback = {"live_status": 0, "room_id": _mp_int(room_id) or 6,
                "url": f"https://live.bilibili.com/{room_id}", "title": ""}
    try:
        # acc/info 易 -799 限流，直播间直查实测稳定；live_status 1=直播中
        data = _bili_get(
            "https://api.live.bilibili.com/room/v1/Room/get_info",
            {"room_id": room_id})
        live = {
            "live_status": _mp_int(data.get("live_status")),
            "room_id": _mp_int(data.get("short_id")) or fallback["room_id"],
            "url": fallback["url"],
            "title": data.get("title") or "",
        }
    except Exception as exc:
        log(f"lol bilibili live failed: {exc}")
        with _lol_lock:
            live = _lol_live_cache["data"] or fallback
    with _lol_lock:
        _lol_live_cache["at"] = time.time()
        _lol_live_cache["data"] = live
    return live


def _lol_live_idle():
    """非比赛时间不查直播间：回上次状态（多半未开播）或兜底链接。"""
    with _lol_lock:
        live = _lol_live_cache["data"]
    if live:
        return live
    room_id = os.environ.get("LOL_BILI_LIVE_ROOM", "6").strip() or "6"
    return {"live_status": 0, "room_id": _mp_int(room_id) or 6,
            "url": f"https://live.bilibili.com/{room_id}", "title": ""}


def lol_bilibili():
    now = time.time()
    with _lol_lock:
        cached = _lol_cache["data"]
    mode, ttl, check_live = _lol_fetch_mode(
        _lol_schedule_events(),
        (cached or {}).get("videos") or [], now)
    with _lol_lock:
        fresh = cached is not None and now - _lol_cache["at"] < ttl
    if not fresh:
        try:
            cols = _lol_fetch_collections()
            videos = []
            seen_bvid = set()
            per_col = []  # [(合集, 该合集回放)]，判最新合集要用
            for col in cols:
                # 增量：合集稿件总数没变就用上次解析结果，不拉稿件页；
                # 总数变化/新合集才拉。total 为 0（列表没给）不敢信，
                # 照常拉，避免把新回放漏掉。
                key = (col["kind"], col["id"])
                with _lol_lock:
                    prev = _lol_archive_cache.get(key)
                if prev and col["total"] and \
                        prev["total"] == col["total"] and \
                        prev["name"] == col["name"]:
                    col_videos = prev["videos"]
                else:
                    try:
                        col_videos = _lol_parse_videos(
                            col, _lol_fetch_archives(col))
                        with _lol_lock:
                            _lol_archive_cache[key] = {
                                "total": col["total"],
                                "name": col["name"],
                                "videos": col_videos,
                            }
                    except Exception as exc:  # 单合集失败不拖垮其余联赛
                        log(f"lol bilibili archives {col['name']!r} "
                            f"failed: {exc}")
                        # 拉失败保留上次回放，且不更新总数指纹，
                        # 下次刷新还会重试这个合集
                        col_videos = prev["videos"] if prev else []
                per_col.append((col, col_videos))
                for v in col_videos:  # 复用/重复合集会带出同一条回放
                    if v["bvid"] not in seen_bvid:
                        seen_bvid.add(v["bvid"])
                        videos.append(v)
                time.sleep(0.3)
            collections = {}
            for league in ("LPL", "FST", "Worlds", "MSI", "EWC"):
                latest = _lol_latest_collection(
                    [(c, vs) for c, vs in per_col if c["league"] == league])
                if latest:
                    collections[league] = latest
            cached = {
                "mid": LOL_BILI_MID,
                "lists_url":
                    f"https://space.bilibili.com/{LOL_BILI_MID}/lists",
                "collections": collections,
                "videos": videos,
                "updated_at": int(time.time() * 1000),
            }
            with _lol_lock:
                _lol_cache["at"] = time.time()
                _lol_cache["data"] = cached
        except Exception as exc:
            log(f"lol bilibili failed: {exc}")
            if cached is None:
                cached = {
                    "mid": LOL_BILI_MID,
                    "lists_url":
                        f"https://space.bilibili.com/{LOL_BILI_MID}/lists",
                    "collections": {}, "videos": [],
                    "updated_at": int(time.time() * 1000),
                    "error": str(exc),
                }
    result = dict(cached)
    result["fetch_mode"] = mode
    result["live"] = _lol_live() if check_live else _lol_live_idle()
    return result


# ---------- 天文与节假日（/astro、/holiday） ----------
# /astro 纯本地天文计算：日月位置公式取自 SunCalc（BSD 许可，
# Vladimir Agafonkin），无外部 API、无密钥。/holiday 的法定假期
# 来自 holiday-cn 年度 JSON（国务院放假通知整理），按年缓存，
# 上游失败回旧缓存；农历与二十四节气按天文历法本地推算
# （朔日定月首、冬至所在月为十一月、无中气月为闰月）。
import math
from datetime import date as _date

ASTRO_LAT = float(os.environ.get("ASTRO_LAT", "39.9042") or 39.9042)
ASTRO_LON = float(os.environ.get("ASTRO_LON", "116.4074") or 116.4074)
ASTRO_CITY = os.environ.get("ASTRO_CITY", "北京").strip() or "北京"
ASTRO_TZ_OFFSET = float(os.environ.get("ASTRO_TZ_OFFSET", "8") or 8)
_HOLIDAY_URLS = (
    "https://cdn.jsdelivr.net/gh/NateScarlet/holiday-cn@master/{y}.json",
    "https://raw.githubusercontent.com/NateScarlet/holiday-cn/master/{y}.json",
)
_RAD = math.pi / 180
_DAY_MS = 86400000
_J1970 = 2440588
_J2000 = 2451545


def _to_julian(ms):
    return ms / _DAY_MS - 0.5 + _J1970


def _from_julian(j):
    return (j + 0.5 - _J1970) * _DAY_MS


def _to_days(ms):
    return _to_julian(ms) - _J2000


def _sun_coords(d):
    m = _RAD * (357.5291 + 0.98560028 * d)
    c = _RAD * (1.9148 * math.sin(m) + 0.02 * math.sin(2 * m)
                + 0.0003 * math.sin(3 * m))
    p = _RAD * 102.9372
    lon = m + c + p + math.pi
    e = _RAD * 23.4397
    return {
        "dec": math.asin(math.sin(e) * math.sin(lon)),
        "ra": math.atan2(math.sin(lon) * math.cos(e), math.cos(lon)),
        "lon": lon,
    }


def _moon_coords(d):
    lon0 = _RAD * (218.316 + 13.176396 * d)
    m = _RAD * (134.963 + 13.064993 * d)
    f = _RAD * (93.272 + 13.229350 * d)
    lon = lon0 + _RAD * 6.289 * math.sin(m)
    lat = _RAD * 5.128 * math.sin(f)
    e = _RAD * 23.4397
    return {
        "ra": math.atan2(math.sin(lon) * math.cos(e)
                         - math.tan(lat) * math.sin(e), math.cos(lon)),
        "dec": math.asin(math.sin(lat) * math.cos(e)
                         + math.cos(lat) * math.sin(e) * math.sin(lon)),
        "dist": 385001 - 20905 * math.cos(m),
        "lon": lon,
    }


def _sidereal(d, lw):
    return _RAD * (280.16 + 360.9856235 * d) - lw


def _altitude(ms, lat, lon, coords):
    lw = _RAD * -lon
    phi = _RAD * lat
    h = _sidereal(_to_days(ms), lw) - coords["ra"]
    return math.asin(math.sin(phi) * math.sin(coords["dec"])
                     + math.cos(phi) * math.cos(coords["dec"]) * math.cos(h))


def _sun_times(day_start_ms, lat, lon):
    """day_start_ms 为当地零点的 epoch 毫秒；返回日出/日落 epoch 毫秒。"""
    lw = _RAD * -lon
    phi = _RAD * lat
    d = _to_days(day_start_ms + 43200000)
    n = round(d - 0.0009 - lw / (2 * math.pi))
    ds = 0.0009 + lw / (2 * math.pi) + n
    m = _RAD * (357.5291 + 0.98560028 * ds)
    c = _RAD * (1.9148 * math.sin(m) + 0.02 * math.sin(2 * m)
                + 0.0003 * math.sin(3 * m))
    lon_sun = m + c + _RAD * 102.9372 + math.pi
    dec = math.asin(math.sin(_RAD * 23.4397) * math.sin(lon_sun))
    j_noon = _J2000 + ds + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * lon_sun)
    cos_h = ((math.sin(_RAD * -0.833) - math.sin(phi) * math.sin(dec))
             / (math.cos(phi) * math.cos(dec)))
    if cos_h < -1 or cos_h > 1:
        return None, None
    h = math.acos(cos_h)
    a = 0.0009 + (h + lw) / (2 * math.pi) + n
    j_set = _J2000 + a + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * lon_sun)
    j_rise = j_noon - (j_set - j_noon)
    return _from_julian(j_rise), _from_julian(j_set)


def _moon_illumination(ms):
    d = _to_days(ms)
    s = _sun_coords(d)
    m = _moon_coords(d)
    sdist = 149598000
    phi = math.acos(max(-1.0, min(1.0,
        math.sin(s["dec"]) * math.sin(m["dec"])
        + math.cos(s["dec"]) * math.cos(m["dec"])
        * math.cos(s["ra"] - m["ra"]))))
    inc = math.atan2(sdist * math.sin(phi), m["dist"] - sdist * math.cos(phi))
    angle = math.atan2(
        math.cos(s["dec"]) * math.sin(s["ra"] - m["ra"]),
        math.sin(s["dec"]) * math.cos(m["dec"])
        - math.cos(s["dec"]) * math.sin(m["dec"]) * math.cos(s["ra"] - m["ra"]))
    return {
        "fraction": (1 + math.cos(inc)) / 2,
        "phase": 0.5 + 0.5 * inc * (-1 if angle < 0 else 1) / math.pi,
    }


def _moon_times(day_start_ms, lat, lon):
    """在当地一天内找月出/月落（SunCalc 的两小时步进插值法）。"""
    hc = 0.133 * _RAD
    h0 = _altitude(day_start_ms, lat, lon,
                   _moon_coords(_to_days(day_start_ms))) - hc
    rise = sett = None
    for i in range(1, 25, 2):
        h1 = _altitude(day_start_ms + i * 3600000, lat, lon,
                       _moon_coords(_to_days(day_start_ms + i * 3600000))) - hc
        h2 = _altitude(day_start_ms + (i + 1) * 3600000, lat, lon,
                       _moon_coords(_to_days(day_start_ms + (i + 1) * 3600000))) - hc
        a = (h0 + h2) / 2 - h1
        b = (h2 - h0) / 2
        xe = -b / (2 * a) if a else 0
        ye = (a * xe + b) * xe + h1
        d = b * b - 4 * a * h1
        roots = 0
        x1 = x2 = 0
        if d >= 0:
            dx = math.sqrt(d) / (abs(a) * 2) if a else 0
            x1, x2 = xe - dx, xe + dx
            roots = int(abs(x1) <= 1) + int(abs(x2) <= 1)
            if x1 < -1:
                x1 = x2
        if roots == 1:
            if h0 < 0:
                rise = i + x1
            else:
                sett = i + x1
        elif roots == 2:
            rise = i + (x2 if ye < 0 else x1)
            sett = i + (x1 if ye < 0 else x2)
        if rise is not None and sett is not None:
            break
        h0 = h2
    conv = lambda v: None if v is None else day_start_ms + v * 3600000
    return conv(rise), conv(sett)


def _local_day_start_ms(now_ms):
    offset_ms = ASTRO_TZ_OFFSET * 3600000
    return math.floor((now_ms + offset_ms) / _DAY_MS) * _DAY_MS - offset_ms


def _fmt_hm(ms, day_start_ms):
    if ms is None:
        return None
    mins = int(round((ms - day_start_ms) / 60000)) % 1440
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _mins_of(ms, day_start_ms):
    return None if ms is None else int(round((ms - day_start_ms) / 60000))


_PHASE_NAMES = ("新月", "蛾眉月", "上弦月", "盈凸月",
                "满月", "亏凸月", "下弦月", "残月")


def _phase_name(phase, fraction):
    for center, name in ((0.0, "新月"), (0.25, "上弦月"),
                         (0.5, "满月"), (0.75, "下弦月")):
        if abs((phase - center + 0.5) % 1 - 0.5) < 0.02:
            return name
    if phase < 0.5:
        return "蛾眉月" if fraction < 0.5 else "盈凸月"
    return "亏凸月" if fraction >= 0.5 else "残月"


def _next_full_moon_ms(now_ms, phase):
    est = now_ms + ((0.5 - phase) % 1) * 29.53058867 * _DAY_MS
    best_ms, best_frac = est, -1.0
    t = est - _DAY_MS
    while t <= est + _DAY_MS:
        frac = _moon_illumination(t)["fraction"]
        if frac > best_frac:
            best_ms, best_frac = t, frac
        t += 600000
    return best_ms


def astro_stats():
    now_ms = time.time() * 1000
    day_start = _local_day_start_ms(now_ms)
    sunrise, sunset = _sun_times(day_start, ASTRO_LAT, ASTRO_LON)
    moonrise, moonset = _moon_times(day_start, ASTRO_LAT, ASTRO_LON)
    moonset_next_day = False
    if moonset is None or (moonrise is not None and moonset < moonrise):
        # 今天的月落已在凌晨过去（或今天无月落）时取明天的，标「明日」
        _, next_set = _moon_times(day_start + _DAY_MS, ASTRO_LAT, ASTRO_LON)
        if next_set is not None:
            moonset, moonset_next_day = next_set, True
    illum = _moon_illumination(now_ms)
    phase, fraction = illum["phase"], illum["fraction"]
    full_ms = _next_full_moon_ms(now_ms, phase)
    local = datetime.fromtimestamp(now_ms / 1000,
                                   timezone(timedelta(hours=ASTRO_TZ_OFFSET)))
    full_local = datetime.fromtimestamp(
        full_ms / 1000, timezone(timedelta(hours=ASTRO_TZ_OFFSET)))
    day_len_min = (None if sunrise is None or sunset is None
                   else int(round((sunset - sunrise) / 60000)))
    return {
        "city": ASTRO_CITY,
        "date": local.strftime("%Y-%m-%d"),
        "sunrise": _fmt_hm(sunrise, day_start),
        "sunset": _fmt_hm(sunset, day_start),
        "sunrise_min": _mins_of(sunrise, day_start),
        "sunset_min": _mins_of(sunset, day_start),
        "day_length_min": day_len_min,
        "day_length_text": (None if day_len_min is None else
                            f"{day_len_min // 60} 时 {day_len_min % 60} 分"),
        "moonrise": _fmt_hm(moonrise, day_start),
        "moonset": _fmt_hm(moonset, day_start),
        "moonrise_min": _mins_of(moonrise, day_start),
        "moonset_next_day": moonset_next_day,
        "moon_age_days": round(phase * 29.53058867, 1),
        "illumination": round(fraction, 4),
        "illumination_percent": round(fraction * 100),
        "phase": round(phase, 4),
        "phase_name": _phase_name(phase, fraction),
        "waxing": phase < 0.5,
        "next_full_moon": full_local.strftime("%Y-%m-%d %H:%M"),
        "next_full_moon_text": f"{full_local.month}月{full_local.day}日 "
                               f"{full_local:%H:%M}",
        "is_daytime": bool(sunrise and sunset and sunrise <= now_ms < sunset),
        "updated_at": int(now_ms / 1000),
    }


# ---------- 农历与节气（天文历法推算） ----------
_SOLAR_TERMS = (
    "小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
    "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
    "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至",
)  # 黄经 285° 起每 15° 一个
_TERM_CUSTOMS = {
    "小寒": ("一年最冷的时候要来了，注意添衣。", ["添衣防寒", "喝热汤", "早睡"]),
    "大寒": ("寒到极处，静待春归。", ["吃年糕", "喝热汤", "备年货"]),
    "立春": ("春天的第一天，万物开始苏醒。", ["咬春", "吃春饼", "迎春"]),
    "雨水": ("雨水增多，草木萌动。", ["喝粥养胃", "防潮", "春捂"]),
    "惊蛰": ("春雷乍动，蛰虫惊醒。", ["吃梨", "春耕", "防虫"]),
    "春分": ("昼夜平分，春意正浓。", ["竖蛋", "吃春菜", "踏青"]),
    "清明": ("气清景明，慎终追远。", ["扫墓祭祖", "踏青", "吃青团"]),
    "谷雨": ("雨生百谷，春将尽、夏将至。", ["喝谷雨茶", "吃香椿", "赏牡丹"]),
    "立夏": ("夏天的第一天，万物繁茂。", ["称人", "吃蛋", "尝新"]),
    "小满": ("麦粒渐满，还未全熟。", ["吃苦菜", "防暑", "祈蚕"]),
    "芒种": ("有芒的麦子快收，有芒的稻子可种。", ["煮梅", "送花神", "农忙"]),
    "夏至": ("一年里白昼最长的一天。", ["吃面", "避暑", "祭神祀祖"]),
    "小暑": ("暑气渐盛，还未到最热。", ["吃藕", "喝绿豆汤", "防暑"]),
    "大暑": ("一年最热的时候，注意防暑。", ["喝伏茶", "吃仙草", "晒伏姜"]),
    "立秋": ("秋天的第一天，暑去凉来。", ["贴秋膘", "啃秋", "晒秋"]),
    "处暑": ("暑气到此为止，秋意渐浓。", ["放河灯", "吃鸭子", "开渔"]),
    "白露": ("露凝而白，秋意渐深。", ["喝白露茶", "吃龙眼", "防秋燥"]),
    "秋分": ("昼夜平分，秋色平分。", ["祭月", "吃秋菜", "送秋牛"]),
    "寒露": ("露水更寒，菊花盛开。", ["赏菊", "登高", "防寒"]),
    "霜降": ("天气渐冷，开始有霜。", ["吃柿子", "赏红叶", "进补"]),
    "立冬": ("冬天的第一天，万物收藏。", ["吃饺子", "补冬", "酿黄酒"]),
    "小雪": ("开始下雪，雪量还小。", ["腌腊肉", "吃糍粑", "防寒"]),
    "大雪": ("雪量渐大，天地苍茫。", ["进补", "腌肉", "赏雪"]),
    "冬至": ("一年里白昼最短的一天，过了今天，一天比一天长。",
             ["吃汤圆", "吃饺子", "数九寒天"]),
}
_FESTIVAL_CUSTOMS = {
    "元旦": ("新年第一天，万象更新。", ["跨年", "新年计划"]),
    "春节": ("新年第一天，万事顺遂。", ["贴春联", "拜年", "吃饺子"]),
    "元宵": ("正月十五月儿圆，灯火良宵。", ["赏花灯", "吃汤圆", "猜灯谜"]),
    "清明": ("气清景明，慎终追远。", ["扫墓祭祖", "踏青", "吃青团"]),
    "劳动节": ("致敬每一位劳动者。", ["出游", "休息"]),
    "端午": ("五月初五，粽叶飘香。", ["吃粽子", "赛龙舟", "挂艾草"]),
    "七夕": ("牛郎织女鹊桥相会。", ["乞巧", "观星"]),
    "中秋": ("月圆之夜，记得抬头看月亮。", ["赏月", "吃月饼", "团圆"]),
    "重阳": ("九月初九，登高望远。", ["登高", "赏菊", "敬老"]),
    "腊八": ("过了腊八就是年。", ["喝腊八粥", "泡腊八蒜"]),
    "小年": ("祭灶迎新，年味渐浓。", ["祭灶", "扫尘", "吃灶糖"]),
    "除夕": ("一夜连双岁，五更分二年。", ["年夜饭", "守岁", "贴春联"]),
    "国庆": ("举国同庆，山河锦绣。", ["出游", "看升旗"]),
}
# 重大节日：农历（月, 日）；除夕为腊月最后一天，单独处理
_LUNAR_FESTIVALS = {
    "春节": (1, 1), "元宵": (1, 15), "端午": (5, 5), "七夕": (7, 7),
    "中秋": (8, 15), "重阳": (9, 9), "腊八": (12, 8), "小年": (12, 23),
}
_SOLAR_FESTIVALS = {"元旦": (1, 1), "劳动节": (5, 1), "国庆": (10, 1)}
_LUNAR_MONTH_NAMES = ("正月", "二月", "三月", "四月", "五月", "六月",
                      "七月", "八月", "九月", "十月", "冬月", "腊月")
_LUNAR_DAY_NAMES = (
    "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八",
    "初九", "初十", "十一", "十二", "十三", "十四", "十五", "十六",
    "十七", "十八", "十九", "二十", "廿一", "廿二", "廿三", "廿四",
    "廿五", "廿六", "廿七", "廿八", "廿九", "三十",
)


def _sun_longitude(ms):
    return (_sun_coords(_to_days(ms))["lon"] / _RAD) % 360


def _elongation(ms):
    """月亮相对太阳的黄经差（度），朔时为 0。"""
    d = _to_days(ms)
    return ((_moon_coords(d)["lon"] - _sun_coords(d)["lon"]) / _RAD) % 360


def _bisect_crossing(fn, target, lo_ms, hi_ms):
    """在 [lo, hi] 内找 fn 穿过 target 的时刻（fn 单调递增、按 360 取模）。"""
    def diff(ms):
        return (fn(ms) - target + 180) % 360 - 180
    flo = diff(lo_ms)
    for _ in range(40):
        mid = (lo_ms + hi_ms) / 2
        if (diff(mid) < 0) == (flo < 0):
            lo_ms = mid
        else:
            hi_ms = mid
    return (lo_ms + hi_ms) / 2


def _find_crossings(fn, targets, start_ms, end_ms):
    """扫描区间内 fn 穿过各 target 的全部时刻，返回 [(ms, target)]。"""
    out = []
    step = 6 * 3600000
    prev_ms, prev_val = start_ms, fn(start_ms)
    t = start_ms + step
    while t <= end_ms:
        val = fn(t)
        for target in targets:
            before = (prev_val - target + 180) % 360 - 180
            after = (val - target + 180) % 360 - 180
            if before < 0 <= after and after - before < 180:
                out.append((_bisect_crossing(fn, target, prev_ms, t), target))
        prev_ms, prev_val = t, val
        t += step
    return sorted(out)


def _local_date_of(ms):
    return datetime.fromtimestamp(
        ms / 1000, timezone(timedelta(hours=ASTRO_TZ_OFFSET))).date()


def _solar_terms_around(today):
    """today 前后各约一年内的节气 [(date, name)]，按日期排序。"""
    start = (datetime(today.year - 1, 1, 1, tzinfo=timezone.utc).timestamp()
             * 1000)
    end = (datetime(today.year + 2, 1, 1, tzinfo=timezone.utc).timestamp()
           * 1000)
    terms = []
    for ms, lon in _find_crossings(_sun_longitude,
                                   [15 * i for i in range(24)], start, end):
        idx = int(round(((lon - 285) % 360) / 15)) % 24
        terms.append((_local_date_of(ms), _SOLAR_TERMS[idx]))
    return sorted(set(terms))


def _lunar_months_around(today):
    """返回覆盖 today 前后约一年的农历月表
    [(朔日 date, 月序 1-12, 是否闰月)]，按朔日排序。"""
    start = (datetime(today.year - 2, 6, 1, tzinfo=timezone.utc).timestamp()
             * 1000)
    end = (datetime(today.year + 2, 6, 1, tzinfo=timezone.utc).timestamp()
           * 1000)
    new_moons = [_local_date_of(ms)
                 for ms, _ in _find_crossings(_elongation, [0], start, end)]
    zhongqi = [_local_date_of(ms)
               for ms, _ in _find_crossings(_sun_longitude,
                                            [30 * i for i in range(12)],
                                            start, end)]
    dongzhi = [_local_date_of(ms)
               for ms, _ in _find_crossings(_sun_longitude, [270],
                                            start, end)]
    # 月首去重并排序；每个朔日到下个朔日前一天为一个月
    starts = sorted(set(new_moons))
    months = []
    for i, s in enumerate(starts[:-1]):
        months.append({"start": s, "end": starts[i + 1] - timedelta(days=1),
                       "num": None, "leap": False})
    # 冬至所在月为十一月；相邻两冬至间 13 个月时，首个无中气月为闰月
    for dz_a, dz_b in zip(dongzhi, dongzhi[1:]):
        span = [m for m in months if dz_a - timedelta(days=40) <= m["start"]
                <= dz_b]
        first = next((m for m in span if m["start"] <= dz_a <= m["end"]),
                     None)
        if first is None:
            continue
        idx = months.index(first)
        seq = months[idx:idx + 14]
        leap_at = None
        if len(seq) >= 13 and seq[12]["start"] <= dz_b <= seq[12]["end"]:
            for j, m in enumerate(seq[:13]):
                if not any(m["start"] <= z <= m["end"] for z in zhongqi):
                    leap_at = j
                    break
        num = 11
        for j, m in enumerate(seq):
            if j == leap_at:
                m["num"], m["leap"] = seq[j - 1]["num"], True
                continue
            m["num"], m["leap"] = num, False
            num = num % 12 + 1
            if m["start"] > dz_b:
                break
    return [m for m in months if m["num"] is not None]


def _lunar_of(day, months):
    for m in months:
        if m["start"] <= day <= m["end"]:
            dnum = (day - m["start"]).days + 1
            name = ("闰" if m["leap"] else "") + _LUNAR_MONTH_NAMES[m["num"] - 1]
            return {"month": m["num"], "day": dnum, "leap": m["leap"],
                    "month_name": name,
                    "text": name + _LUNAR_DAY_NAMES[dnum - 1],
                    "month_length": (m["end"] - m["start"]).days + 1}
    return None


# ---------- 法定假期（holiday-cn） ----------
_holiday_cache = {}
_holiday_lock = threading.Lock()


def _holiday_year(year):
    with _holiday_lock:
        hit = _holiday_cache.get(year)
    if hit and time.time() - hit[0] < 86400:
        return hit[1]
    data = None
    for tpl in _HOLIDAY_URLS:
        try:
            req = urllib.request.Request(tpl.format(y=year),
                                         headers={"User-Agent": "hub"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except Exception as exc:
            log(f"holiday-cn {year} fetch failed: {exc}")
    if data is None:  # 上游失败回旧缓存，没有旧缓存才报错
        if hit:
            return hit[1]
        raise RuntimeError(f"holiday-cn {year} 数据获取失败")
    with _holiday_lock:
        _holiday_cache[year] = (time.time(), data)
    return data


def _holiday_days(today):
    """合并今年与明年的假期日 {date: (name, is_off)}。"""
    out = {}
    for year in (today.year, today.year + 1):
        try:
            payload = _holiday_year(year)
        except Exception:
            if year == today.year:
                raise
            continue  # 明年数据未发布时不拖垮今年
        for item in payload.get("days") or []:
            try:
                d = _date.fromisoformat(item["date"])
            except (KeyError, ValueError):
                continue
            out[d] = (item.get("name") or "", bool(item.get("isOffDay")))
    return out


def _festival_occurrences(today, months, terms):
    """today 起 400 天内的重大节日 [(date, name)]。"""
    out = []
    for offset in range(400):
        day = today + timedelta(days=offset)
        for name, (mo, da) in _SOLAR_FESTIVALS.items():
            if (day.month, day.day) == (mo, da):
                out.append((day, name))
        lunar = _lunar_of(day, months)
        if lunar and not lunar["leap"]:
            for name, (mo, da) in _LUNAR_FESTIVALS.items():
                if (lunar["month"], lunar["day"]) == (mo, da):
                    out.append((day, name))
            if (lunar["month"] == 12
                    and lunar["day"] == lunar["month_length"]):
                out.append((day, "除夕"))
    for day, name in terms:
        if name == "清明" and today <= day < today + timedelta(days=400):
            out.append((day, "清明"))
    return sorted(set(out))


def _season_of_term(name):
    idx = _SOLAR_TERMS.index(name)
    return ("winter", "spring", "summer", "autumn")[(idx + 2) // 6 % 4]


def holiday_stats():
    now = datetime.now(timezone(timedelta(hours=ASTRO_TZ_OFFSET)))
    today = now.date()
    days = _holiday_days(today)
    months = _lunar_months_around(today)
    terms = _solar_terms_around(today)
    lunar = _lunar_of(today, months)

    # 法定假期分组：连续休息日为一段连休
    groups = []
    for d in sorted(days):
        name, off = days[d]
        if not off:
            continue
        if (groups and groups[-1]["name"] == name
                and (d - groups[-1]["end"]).days == 1):
            groups[-1]["end"] = d
            groups[-1]["off_days"] += 1
        else:
            groups.append({"name": name, "start": d, "end": d, "off_days": 1})
    adjusted = sorted(d for d, (_, off) in days.items() if not off)
    for g in groups:
        g["has_adjusted"] = any(
            days[d][0] == g["name"]
            and abs((d - g["start"]).days) <= 16 for d in adjusted)
    upcoming = [g for g in groups if g["end"] >= today]
    next_holiday = None
    if upcoming:
        g = upcoming[0]
        next_holiday = {
            "name": g["name"],
            "start": g["start"].isoformat(),
            "end": g["end"].isoformat(),
            "start_text": f"{g['start'].month}月{g['start'].day}日",
            "end_text": f"{g['end'].month}月{g['end'].day}日",
            "start_weekday": "一二三四五六日"[g["start"].weekday()],
            "end_weekday": "一二三四五六日"[g["end"].weekday()],
            "days_until": max(0, (g["start"] - today).days),
            "off_days": g["off_days"],
            "has_adjusted": g["has_adjusted"],
            "ongoing": g["start"] <= today <= g["end"],
            "day_index": (today - g["start"]).days + 1
                         if g["start"] <= today <= g["end"] else None,
        }
    spring = next((g for g in upcoming if g["name"] == "春节"), None)
    next_adjusted = next((d for d in adjusted if d >= today), None)
    # 距周末：周六/周日为 0（今天就是周末）
    days_to_weekend = 0 if today.weekday() >= 5 else 5 - today.weekday()

    today_info = days.get(today)
    is_off = bool(today_info and today_info[1]) or (
        today_info is None and today.weekday() >= 5)
    is_adjusted = bool(today_info and not today_info[1])

    strip = []
    for offset in range(13):
        d = today + timedelta(days=offset)
        info = days.get(d)
        strip.append({
            "date": d.isoformat(), "day": d.day,
            "weekday": "一二三四五六日"[d.weekday()],
            "is_today": offset == 0,
            "is_weekend": d.weekday() >= 5,
            "is_off": bool(info and info[1]),
            "is_adjusted": bool(info and not info[1]),
            "holiday_name": info[0] if info and info[1] else None,
        })

    term_today = next((n for d, n in terms if d == today), None)
    term_next = next(((d, n) for d, n in terms if d > today), None)
    festivals = _festival_occurrences(today, months, terms)
    fest_today = next((n for d, n in festivals if d == today), None)
    fest_next = next(((d, n) for d, n in festivals if d > today), None)

    def hero_of(kind, name, when):
        customs = (_TERM_CUSTOMS if kind == "solar" else _FESTIVAL_CUSTOMS)
        line, caps = customs.get(name, ("", []))
        return {
            "show": True, "kind": kind, "name": name,
            "level": "today" if when == today else "soon",
            "days_until": (when - today).days,
            "date": when.isoformat(),
            "date_text": f"{when.month}月{when.day}日 "
                         f"周{'一二三四五六日'[when.weekday()]}",
            "lunar_text": lunar["text"] if lunar and when == today else None,
            "line": line, "caps": caps,
            "season": _season_of_term(name) if kind == "solar" else None,
        }

    hero = {"show": False}
    if fest_today:
        hero = hero_of("festival", fest_today, today)
    elif term_today:
        hero = hero_of("solar", term_today, today)
    elif fest_next and (fest_next[0] - today).days <= 3:
        hero = hero_of("festival", fest_next[1], fest_next[0])
    elif term_next and (term_next[0] - today).days <= 3:
        hero = hero_of("solar", term_next[1], term_next[0])

    return {
        "date": today.isoformat(),
        "date_text": f"{today.month}月{today.day}日 "
                     f"周{'一二三四五六日'[today.weekday()]}",
        "weekday": "一二三四五六日"[today.weekday()],
        "lunar": lunar,
        "is_off_day": is_off,
        "is_adjusted_workday": is_adjusted,
        "today_label": "今天放假" if is_off else "今天上班",
        "next_holiday": next_holiday,
        "spring_festival": None if spring is None else {
            "days_until": max(0, (spring["start"] - today).days),
            "off_days": spring["off_days"],
        },
        "days_to_weekend": days_to_weekend,
        "next_adjusted_workday": None if next_adjusted is None else {
            "date": next_adjusted.isoformat(),
            "date_text": f"{next_adjusted.month}月{next_adjusted.day}日",
            "weekday": "一二三四五六日"[next_adjusted.weekday()],
            "days_until": (next_adjusted - today).days,
        },
        "calendar_strip": strip,
        "solar_term_today": term_today,
        "solar_term_next": None if term_next is None else {
            "name": term_next[1], "date": term_next[0].isoformat(),
            "days_until": (term_next[0] - today).days,
        },
        "festival_today": fest_today,
        "festival_next": None if fest_next is None else {
            "name": fest_next[1], "date": fest_next[0].isoformat(),
            "days_until": (fest_next[0] - today).days,
        },
        "hero": hero,
        "updated_at": int(time.time() * 1000),
    }


# ---------- 模块：Open-Box（旁路由代理聚合 + 节点切换） ----------
# 上游接口：connections 已实测，其余按前端 chunk 字段防御式解析、
# 未经真实响应验证。鉴权 Bearer 密钥只存 hub.env，浏览器只拿
# HUB_TOKEN 调 hub，不接触上游密钥。各路独立缓存并行取数，单路
# 失败进 errors 不拖垮整体；connections 与 proxies 都失败才 502。
def _normalize_openbox_url(raw):
    url = (raw or "").strip().split("#")[0].rstrip("/")
    if not url:
        url = "http://192.168.1.2:3036"
    if "://" not in url:
        url = "http://" + url
    return url


OPENBOX_URL = _normalize_openbox_url(os.environ.get("OPENBOX_URL"))
_OPENBOX_TARGET = urllib.parse.urlparse(OPENBOX_URL).netloc or OPENBOX_URL
OPENBOX_API_KEY = os.environ.get("OPENBOX_API_KEY", "").strip()
HUB_TOKEN = os.environ.get("HUB_TOKEN", "").strip()
_OPENBOX_GROUP_TYPES = {"selector", "select", "urltest", "url-test",
                        "fallback", "loadbalance", "load-balance", "relay"}
# 地区/功能子组后缀：命中者不算业务组（前端只显示业务卡，子组靠穿透）
_OPENBOX_SUBGROUP_MARKS = ("-自动", "-手动", "-手选", "-负载",
                           "-故转", "-自建", "-住宅")
_OPENBOX_SITES = (
    {"id": "baidu", "name": "百度",
     "url": "https://www.baidu.com/favicon.ico"},
    {"id": "google", "name": "Google",
     "url": "https://www.google.com/generate_204"},
    {"id": "openai", "name": "OpenAI",
     "url": "https://api.openai.com/v1/models"},
    {"id": "telegram", "name": "Telegram",
     "url": "https://telegram.org/favicon.ico"},
)
_openbox_sample = {"at": None, "down": None, "up": None}
_openbox_sample_lock = threading.Lock()
_openbox_select_lock = threading.Lock()
_openbox_history = []          # 服务端采样环形缓冲，最多 60 点
_openbox_history_lock = threading.Lock()
_openbox_site_probe_at = 0.0   # 站点测速 POST 节流：至多每 60 秒一次
_openbox_site_probe_lock = threading.Lock()


def _hub_token_authorized(headers):
    """HUB_TOKEN 已配置且请求头 X-Hub-Token 与之匹配才为 True。"""
    if not HUB_TOKEN:
        return False
    given = headers.get("X-Hub-Token") or ""
    return hmac.compare_digest(given.encode("utf-8"),
                               HUB_TOKEN.encode("utf-8"))


def _openbox_request(method, path, payload=None):
    req = urllib.request.Request(
        OPENBOX_URL + path, method=method,
        data=None if payload is None else json.dumps(payload).encode())
    req.add_header("Accept", "application/json")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    if OPENBOX_API_KEY:
        req.add_header("Authorization", f"Bearer {OPENBOX_API_KEY}")
    ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
            body = resp.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace").strip()[:200]
        raise RuntimeError(f"Open-Box {method} {path} HTTP {e.code}"
                           + (f": {detail}" if detail else ""))
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Open-Box {method} {path} 请求失败"
                           f"（目标 {_OPENBOX_TARGET}，请核对 hub.env 的"
                           f" OPENBOX_URL 并重启 hub）: {e}")
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        raise RuntimeError(f"Open-Box {method} {path} 返回非 JSON")


def _openbox_num(v):
    if isinstance(v, bool):
        return None
    return _num(v)


def _openbox_int(v):
    n = _openbox_num(v)
    return None if n is None else int(n)


def _openbox_dict(v):
    return v if isinstance(v, dict) else {}


def _openbox_list(v):
    return v if isinstance(v, list) else []


def _openbox_delay(v):
    """延时归一：正数取整，0/缺失/非数一律 None（0 表示不可达）。"""
    n = _openbox_int(v)
    return n if n is not None and n > 0 else None


def _openbox_last_delay(history):
    """history 末项延时（>0 才算数），无有效值回 None。"""
    items = _openbox_list(history)
    if items and isinstance(items[-1], dict):
        return _openbox_delay(items[-1].get("delay"))
    return None


def _openbox_time_ms(v):
    """上游时间归一为毫秒 epoch：秒/毫秒数字、ISO 字符串都认。"""
    n = _openbox_num(v)
    if n is not None:
        if n > 1e12:
            return int(n)
        if n > 1e9:
            return int(n * 1000)
        return None
    if isinstance(v, str) and v.strip():
        try:
            dt = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=8)))
        return int(dt.timestamp() * 1000)
    return None


def _openbox_overview():
    data = _openbox_request("GET", "/api/controller/connections")
    if not isinstance(data, dict):
        raise RuntimeError("Open-Box connections 返回结构异常")
    conns = _openbox_list(data.get("connections"))
    down_total = _openbox_int(data.get("downloadTotal"))
    up_total = _openbox_int(data.get("uploadTotal"))
    # 速率：与上一次采样累计值相减（请求驱动采样）；首次/累计回退为 null
    now = time.time()
    down_rate = up_rate = None
    with _openbox_sample_lock:
        prev = dict(_openbox_sample)
        if down_total is not None and up_total is not None:
            _openbox_sample.update(at=now, down=down_total, up=up_total)
    if (prev["at"] is not None and down_total is not None
            and up_total is not None and now > prev["at"]
            and down_total >= prev["down"] and up_total >= prev["up"]):
        dt = now - prev["at"]
        down_rate = round((down_total - prev["down"]) / dt, 1)
        up_rate = round((up_total - prev["up"]) / dt, 1)
    terminals = {}
    top = []
    for c in conns:
        if not isinstance(c, dict):
            continue
        meta = _openbox_dict(c.get("metadata"))
        down = _openbox_int(c.get("download")) or 0
        up = _openbox_int(c.get("upload")) or 0
        source_ip = meta.get("sourceIP") or ""
        if source_ip:
            term = terminals.setdefault(
                source_ip, {"ip": source_ip, "connections": 0,
                            "download": 0, "upload": 0})
            term["connections"] += 1
            term["download"] += down
            term["upload"] += up
        chains = c.get("chains")
        top.append({
            "host": meta.get("host") or meta.get("destinationIP") or "",
            "chains": chains if isinstance(chains, list) else [],
            "rule": c.get("rule") or "",
            "download": down,
            "upload": up,
            "source_ip": source_ip,
        })
    top.sort(key=lambda x: x["download"] + x["upload"], reverse=True)
    terms = sorted(terminals.values(),
                   key=lambda x: x["download"] + x["upload"], reverse=True)
    return {
        "connections": len(conns),
        "download_total": down_total,
        "upload_total": up_total,
        "down_rate": down_rate,
        "up_rate": up_rate,
        "memory_kernel": _openbox_int(data.get("memory")),
        "terminals": terms[:10],
        "top_connections": top[:15],
        "_terminal_count": len(terms),
    }


def _openbox_resources():
    """返回 (resources, meta)：meta 带采样时间与活跃终端数，不下发。"""
    data = _openbox_request("GET", "/api/openbox/system/resources")
    if not isinstance(data, dict):
        raise RuntimeError("Open-Box resources 返回结构异常")
    cpu = _openbox_dict(data.get("cpu"))
    mem = _openbox_dict(data.get("memory"))
    cores = []
    for core in _openbox_list(cpu.get("cores")):
        if isinstance(core, dict):
            cores.append({"id": core.get("id"),
                          "usage": _openbox_num(core.get("usage"))})
    resources = {
        "cpu_usage": _openbox_num(cpu.get("usage")),
        "cpu_cores": cores,
        "memory": {
            "total": _openbox_int(mem.get("total")),
            "available": _openbox_int(mem.get("available")),
            "used": _openbox_int(mem.get("used")),
            "openbox": _openbox_int(mem.get("openbox")),
            "openbox_panel": _openbox_int(
                mem.get("openboxPanel", mem.get("openbox_panel"))),
            "openbox_kernel": _openbox_int(
                mem.get("openboxKernel", mem.get("openbox_kernel"))),
            "openbox_bridge": _openbox_int(
                mem.get("openboxBridge", mem.get("openbox_bridge"))),
        },
    }
    meta = {"at": _openbox_time_ms(data.get("at")),
            "active_terminals": _openbox_int(data.get("activeTerminals"))}
    return resources, meta


def _openbox_proxies_raw():
    data = _openbox_request("GET", "/api/controller/proxies")
    proxies = data.get("proxies") if isinstance(data, dict) else None
    if not isinstance(proxies, dict):
        raise RuntimeError("Open-Box proxies 返回结构异常")
    return proxies


def _openbox_groups_meta():
    data = _openbox_request("GET", "/api/openbox/groups")
    if isinstance(data, list):
        data = {"groups": data}
    if not isinstance(data, dict):
        raise RuntimeError("Open-Box groups 返回结构异常")
    return {
        "groups": [g for g in _openbox_list(data.get("groups"))
                   if isinstance(g, dict)],
        "subscriptions": [s for s in _openbox_list(data.get("subscriptions"))
                          if isinstance(s, dict)],
        "available_nodes": [n for n in _openbox_list(
            data.get("availableNodes")) if isinstance(n, dict)],
    }


def _openbox_subscriptions():
    data = _openbox_request("GET", "/api/openbox/subscriptions")
    subs = data if isinstance(data, list) else \
        _openbox_list(_openbox_dict(data).get("subscriptions"))
    if not isinstance(data, (dict, list)):
        raise RuntimeError("Open-Box subscriptions 返回结构异常")
    return [s for s in subs if isinstance(s, dict)]


def _openbox_providers():
    data = _openbox_request("GET", "/api/controller/providers/proxies")
    providers = _openbox_dict(data).get("providers")
    if isinstance(providers, list):
        providers = {str(p.get("name")): p for p in providers
                     if isinstance(p, dict) and p.get("name")}
    if not isinstance(providers, dict):
        raise RuntimeError("Open-Box providers 返回结构异常")
    return providers


def _openbox_unlock():
    data = _openbox_request("GET", "/api/openbox/unlock-schedule/status")
    policies = _openbox_dict(data).get("policies")
    if isinstance(policies, list):
        policies = {str(p.get("name") or p.get("policy")): p
                    for p in policies if isinstance(p, dict)
                    and (p.get("name") or p.get("policy"))}
    if not isinstance(policies, dict):
        raise RuntimeError("Open-Box unlock 返回结构异常")
    return policies


def _openbox_failover():
    data = _openbox_request("GET", "/api/openbox/failover/status")
    groups = data if isinstance(data, list) else \
        _openbox_list(_openbox_dict(data).get("groups"))
    if not isinstance(data, (dict, list)):
        raise RuntimeError("Open-Box failover 返回结构异常")
    return [g for g in groups if isinstance(g, dict)]


def _openbox_scores():
    data = _openbox_request("GET", "/api/openbox/node-quality/scores")
    scores = _openbox_dict(data).get("scores")
    if not isinstance(scores, dict):
        raise RuntimeError("Open-Box scores 返回结构异常")
    return scores


def _openbox_latency_history():
    data = _openbox_request("GET", "/api/openbox/latency-history")
    history = _openbox_dict(data).get("history")
    if not isinstance(history, dict):
        raise RuntimeError("Open-Box latency-history 返回结构异常")
    return history


def _openbox_site_history():
    data = _openbox_request("GET", "/api/openbox/site-latency/history")
    history = _openbox_dict(data).get("history")
    if not isinstance(history, dict):
        raise RuntimeError("Open-Box site-latency history 返回结构异常")
    return history


def _openbox_site_probe():
    """触发四站测速。返回 ({site_id: ms|None}, history dict)。"""
    data = _openbox_request("POST", "/api/openbox/site-latency", {
        "sites": [{"id": s["id"], "url": s["url"]}
                  for s in _OPENBOX_SITES]})
    if not isinstance(data, dict):
        raise RuntimeError("Open-Box site-latency 返回结构异常")
    ms_by_id = {}
    for site in _openbox_list(data.get("sites")):
        if isinstance(site, dict) and site.get("id"):
            ms_by_id[str(site["id"])] = _openbox_delay(site.get("ms"))
    history = data.get("history")
    return ms_by_id, history if isinstance(history, dict) else {}


def _openbox_sites(history, probe):
    """组装四站输出：ms 取 POST 结果优先，否则 history 末项（0→null）。"""
    probe_ms, probe_history = probe if probe else ({}, {})
    sites = []
    for site in _OPENBOX_SITES:
        raw = probe_history.get(site["id"]) or \
            _openbox_dict(history).get(site["id"])
        points = []
        for point in _openbox_list(raw):
            if isinstance(point, dict):
                points.append({
                    "time": point.get("time"),
                    "delay": _openbox_int(point.get("delay")),
                })
        if site["id"] in probe_ms:
            ms = probe_ms[site["id"]]
        elif points:
            ms = _openbox_delay(points[-1]["delay"])
        else:
            ms = None
        sites.append({"id": site["id"], "name": site["name"],
                      "url": site["url"], "ms": ms, "history": points})
    return sites


def _openbox_traffic_month(month, no_direct):
    path = f"/api/openbox/traffic/month?month={month}"
    if no_direct:
        path += "&direct=0"
    data = _openbox_request("GET", path)
    if not isinstance(data, dict):
        raise RuntimeError(f"Open-Box traffic {month} 返回结构异常")

    def totals(obj):
        obj = _openbox_dict(obj)
        return {
            "up": _openbox_int(obj.get("up", obj.get("upload"))),
            "down": _openbox_int(obj.get("down", obj.get("download"))),
            "conns": _openbox_int(obj.get("conns",
                                          obj.get("connections"))),
        }

    days = []
    for day in _openbox_list(data.get("days")):
        if isinstance(day, dict):
            days.append({"day": day.get("day"), **totals(day)})
    days.sort(key=lambda d: str(d["day"]))
    return {"month": data.get("month") or month,
            "total": totals(data.get("total")), "days": days}


def _openbox_traffic():
    """上月+当月、含直连与 direct=0 两套。返回 (traffic, 部分错误串|None)；
    四个子请求全失败才抛异常，单月失败以空占位保结构。"""
    today = datetime.now(timezone(timedelta(hours=8))).date()
    first = today.replace(day=1)
    prev = (first - timedelta(days=1)).replace(day=1)
    months = [prev.strftime("%Y-%m"), first.strftime("%Y-%m")]
    jobs = [(m, nd) for nd in (False, True) for m in months]
    results, failures = {}, []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {job: pool.submit(_openbox_traffic_month, *job)
                for job in jobs}
        for job, fut in futs.items():
            try:
                results[job] = fut.result()
            except Exception as e:
                failures.append(str(e))
                results[job] = {
                    "month": job[0],
                    "total": {"up": None, "down": None, "conns": None},
                    "days": [],
                }
    if len(failures) == len(jobs):
        raise RuntimeError("Open-Box traffic 四路都失败: "
                           + "; ".join(failures))
    traffic = {
        "months": [results[(m, False)] for m in months],
        "months_no_direct": [results[(m, True)] for m in months],
    }
    return traffic, ("; ".join(failures) if failures else None)


def _openbox_build_groups(proxies, meta, providers, unlock, failover,
                          scores, latency):
    """由 proxies 全量组 + 各辅助路组装 groups 输出（地区组也在内）。"""
    proxies = proxies or {}
    meta = meta or {"groups": [], "subscriptions": [],
                    "available_nodes": []}
    unlock, scores, latency = unlock or {}, scores or {}, latency or {}

    group_entries = {}
    for name, entry in proxies.items():
        if isinstance(entry, dict) and str(
                entry.get("type") or "").lower() in _OPENBOX_GROUP_TYPES:
            group_entries[entry.get("name") or name] = entry

    def members_of(entry):
        names = []
        for member in _openbox_list(entry.get("all")):
            if isinstance(member, str):
                names.append(member)
            elif isinstance(member, dict) and member.get("name"):
                names.append(str(member["name"]))
        return names

    referenced = set()
    for name, entry in group_entries.items():
        referenced.update(m for m in members_of(entry) if m != name)

    sub_by_node = {}
    for node in meta["available_nodes"]:
        sub = node.get("subscription")
        if isinstance(sub, dict):
            sub = sub.get("name") or sub.get("id")
        if node.get("name") and sub:
            sub_by_node[str(node["name"])] = str(sub)
    provider_by_node = {}
    for key, provider in (providers or {}).items():
        if not isinstance(provider, dict):
            continue
        pname = provider.get("name") or key
        for member in _openbox_list(provider.get("proxies")):
            mname = member if isinstance(member, str) else \
                member.get("name") if isinstance(member, dict) else None
            if mname and str(mname) not in provider_by_node:
                provider_by_node[str(mname)] = str(pname)

    # failover 当前 lane 首节点：组无 now 时的兜底
    failover_now = {}
    for group in failover or []:
        tag = group.get("tag") or group.get("name")
        lanes = [lane for lane in _openbox_list(group.get("lanes"))
                 if isinstance(lane, dict)]
        current = next((lane for lane in lanes
                        if lane.get("id") == group.get("currentLaneId")),
                       None)
        nodes = _openbox_list(_openbox_dict(current).get("nodes"))
        if tag and nodes:
            first = nodes[0]
            name = first if isinstance(first, str) else \
                first.get("name") or first.get("tag") \
                if isinstance(first, dict) else None
            if name:
                failover_now[str(tag)] = str(name)

    delay_cache = {}

    def delay_of(name):
        if name not in delay_cache:
            delay = _openbox_last_delay(latency.get(name))
            if delay is None:
                entry = _openbox_dict(proxies.get(name))
                delay = _openbox_last_delay(entry.get("history"))
            delay_cache[name] = delay
        return delay_cache[name]

    def now_of(name):
        now = _openbox_dict(group_entries.get(name)).get("now")
        return now if isinstance(now, str) and now else \
            failover_now.get(name)

    def is_direct_reject(name):
        entry = _openbox_dict(proxies.get(name))
        etype = str(entry.get("type") or "").lower()
        return name in ("DIRECT", "REJECT") or \
            "direct" in etype or "reject" in etype

    def member(name):
        entry = _openbox_dict(proxies.get(name))
        is_group = name in group_entries
        member_count = available_count = None
        if is_group:
            sub_names = members_of(group_entries[name])
            member_count = len(sub_names)
            available_count = sum(
                1 for m in sub_names
                if delay_of(m) is not None or is_direct_reject(m))
        score = _openbox_num(_openbox_dict(scores.get(name)).get("score"))
        return {
            "name": name,
            "type": entry.get("type"),
            "udp": bool(entry.get("udp")),
            "xudp": bool(entry.get("xudp")),
            "delay": delay_of(name),
            "score": score,
            "subscription": sub_by_node.get(name) or
                            entry.get("provider-name") or
                            provider_by_node.get(name),
            "is_group": is_group,
            "now": now_of(name) if is_group else None,
            "member_count": member_count,
            "available_count": available_count,
        }

    def filtered_of(name):
        policy = _openbox_dict(unlock.get(name))
        status = policy.get("status")
        total = _openbox_int(policy.get("totalCount"))
        if status == "active":
            return {"matched": _openbox_int(policy.get("matchedCount")),
                    "total": total}
        if status == "blocked_untested":
            untested = _openbox_int(policy.get("untestedCount")) or 0
            matched = None if total is None else max(0, total - untested)
            return {"matched": matched, "total": total}
        return None

    def chain_of(name):
        chain, seen, current = [], {name}, now_of(name)
        while current and current not in seen:
            chain.append(current)
            seen.add(current)
            current = now_of(current) if current in group_entries else None
        return chain

    def business_of(name, entry):
        return str(entry.get("type") or "").lower() in ("selector",
                                                        "select") \
            and name not in referenced \
            and name not in ("GLOBAL", "DIRECT", "REJECT") \
            and not any(mark in name for mark in _OPENBOX_SUBGROUP_MARKS)

    groups = []
    for name, entry in group_entries.items():
        groups.append({
            "name": name,
            "type": entry.get("type"),
            "now": now_of(name),
            "business": business_of(name, entry),
            "filtered": filtered_of(name),
            "chain": chain_of(name),
            "members": [member(m) for m in members_of(entry)],
        })
    # meta 里有、proxies 里没有的组（如已禁用）也补齐，前端穿透可查
    for meta_group in meta["groups"]:
        name = meta_group.get("name")
        if isinstance(name, str) and name and name not in group_entries \
                and name not in proxies:
            groups.append({
                "name": name,
                "type": meta_group.get("type") or meta_group.get("kind"),
                "now": failover_now.get(name),
                "business": False,
                "filtered": filtered_of(name),
                "chain": [],
                "members": [],
            })
    return groups


def _openbox_sample_history(overview, resources, resources_meta,
                           active_terminals):
    """采样点追加进环形缓冲（60 点）：按 at 去重、间隔 <2 秒不重复。"""
    if overview is None and resources is None:
        with _openbox_history_lock:
            return [dict(p) for p in _openbox_history]
    at = (resources_meta or {}).get("at") or int(time.time() * 1000)
    mem = _openbox_dict((resources or {}).get("memory"))
    point = {
        "at": at,
        "cpu": (resources or {}).get("cpu_usage"),
        "mem_available": mem.get("available"),
        "mem_used": mem.get("used"),
        "mem_openbox": mem.get("openbox"),
        "connections": (overview or {}).get("connections"),
        "terminals": active_terminals,
        "down_rate": (overview or {}).get("down_rate"),
        "up_rate": (overview or {}).get("up_rate"),
    }
    with _openbox_history_lock:
        last = _openbox_history[-1] if _openbox_history else None
        if last is None or at - last["at"] >= 2000:
            _openbox_history.append(point)
            del _openbox_history[:-60]
        return [dict(p) for p in _openbox_history]


def openbox_stats():
    """各路并行独立取数：单路失败进 errors、其余照常返回；
    connections 与 proxies 都失败抛异常（Handler 回 502）。"""
    global _openbox_site_probe_at
    today = datetime.now(timezone(timedelta(hours=8))).date()
    legs = {
        "connections": ("openbox-connections", _openbox_overview, 4),
        "resources": ("openbox-resources", _openbox_resources, 4),
        "proxies": ("openbox-proxies", _openbox_proxies_raw, 30),
        "groups": ("openbox-groups-meta", _openbox_groups_meta, 30),
        "subscriptions": ("openbox-subscriptions",
                          _openbox_subscriptions, 30),
        "providers": ("openbox-providers", _openbox_providers, 30),
        "unlock": ("openbox-unlock", _openbox_unlock, 30),
        "failover": ("openbox-failover", _openbox_failover, 30),
        "scores": ("openbox-scores", _openbox_scores, 30),
        "latency_history": ("openbox-latency-history",
                            _openbox_latency_history, 30),
        "site_history": ("openbox-site-history",
                         _openbox_site_history, 30),
        "traffic": (f"openbox-traffic-{today:%Y-%m}",
                    _openbox_traffic, 300),
    }
    # 站点测速 POST 只在 /openbox 被请求时触发，至多每 60 秒一次
    probe_due = False
    with _openbox_site_probe_lock:
        if time.time() - _openbox_site_probe_at >= 60:
            _openbox_site_probe_at = time.time()
            probe_due = True

    results, errors = {}, {}
    with ThreadPoolExecutor(max_workers=len(legs) + 1) as pool:
        futs = {name: pool.submit(cached, key, producer, ttl=ttl)
                for name, (key, producer, ttl) in legs.items()}
        if probe_due:
            futs["site_probe"] = pool.submit(_openbox_site_probe)
        for name, fut in futs.items():
            try:
                results[name] = fut.result()
            except Exception as e:
                errors[name] = str(e)

    if "connections" in errors and "proxies" in errors:
        raise RuntimeError("Open-Box connections 与 proxies 两路都失败: "
                           f"connections: {errors['connections']}; "
                           f"proxies: {errors['proxies']}")

    overview = results.get("connections")
    resources, resources_meta = results.get("resources") or (None, None)
    active_terminals = None
    if overview is not None:
        overview = dict(overview)
        terminal_count = overview.pop("_terminal_count", None)
        active_terminals = (resources_meta or {}).get("active_terminals")
        if active_terminals is None:
            active_terminals = terminal_count
        overview = {"connections": overview["connections"],
                    "active_terminals": active_terminals,
                    **{k: v for k, v in overview.items()
                       if k != "connections"}}
    elif resources_meta:
        active_terminals = resources_meta.get("active_terminals")

    traffic, traffic_error = results.get("traffic") or (None, None)
    if traffic_error:
        errors["traffic"] = traffic_error
    site_errors = [errors.pop(k) for k in ("site_history", "site_probe")
                   if k in errors]
    if site_errors:
        errors["sites"] = "; ".join(site_errors)

    meta = results.get("groups")
    groups = _openbox_build_groups(
        results.get("proxies"), meta, results.get("providers"),
        results.get("unlock"), results.get("failover"),
        results.get("scores"), results.get("latency_history"))
    if meta is not None:
        node_count = len(meta["available_nodes"])
    else:
        node_count = len({m["name"] for g in groups for m in g["members"]
                          if not m["is_group"]})
    subscriptions = results.get("subscriptions")
    if subscriptions is not None:
        subscription_count = len(subscriptions)
    elif meta is not None:
        subscription_count = len(meta["subscriptions"])
    else:
        subscription_count = 0

    return {
        "updated_at": int(time.time() * 1000),
        "errors": errors,
        "overview": overview,
        "resources": resources,
        "history": _openbox_sample_history(
            overview, resources, resources_meta, active_terminals),
        "sites": _openbox_sites(results.get("site_history"),
                               results.get("site_probe")),
        "traffic": traffic,
        "counts": {"groups": len(groups), "nodes": node_count,
                   "subscriptions": subscription_count},
        "groups": groups,
    }


def openbox_select(group, name):
    """切换 Selector 组节点，返回 (状态码, 响应对象)。

    白名单：组须存在、type 为 Selector、name 在该组 all 内，否则 400；
    转发上游 PUT 后回读 proxies 确认 now==name 才算成功，不一致回 502。
    """
    if not _openbox_select_lock.acquire(blocking=False):
        return 409, {"ok": False, "error": "已有节点切换进行中，请稍后再试"}
    try:
        try:
            proxies = _openbox_proxies_raw()
        except Exception as e:
            return 502, {"ok": False, "error": str(e)}
        entry = proxies.get(group)
        if not isinstance(entry, dict):
            return 400, {"ok": False, "error": f"策略组不存在: {group}"}
        if str(entry.get("type") or "").lower() not in ("selector", "select"):
            return 400, {"ok": False,
                         "error": f"策略组 {group} 不是 Selector 组，不能手动切换"}
        all_names = entry.get("all")
        if not isinstance(all_names, list) or name not in all_names:
            return 400, {"ok": False,
                         "error": f"节点 {name} 不在策略组 {group} 内"}
        try:
            _openbox_request(
                "PUT",
                "/api/controller/proxies/"
                + urllib.parse.quote(group, safe=""),
                {"name": name})
            after = _openbox_proxies_raw()
        except Exception as e:
            return 502, {"ok": False, "error": str(e)}
        now = (after.get(group) or {}).get("now") \
            if isinstance(after.get(group), dict) else None
        with _cache_lock:
            _cache.pop("openbox-proxies", None)
            _cache.pop("openbox-connections", None)
        if now != name:
            return 502, {"ok": False, "group": group, "now": now,
                         "error": f"切换后回读 now={now!r}，与目标 {name!r} "
                                  "不一致，上游可能未生效"}
        return 200, {"ok": True, "group": group, "now": now}
    finally:
        _openbox_select_lock.release()


# Homepage proxy 丢弃浏览器 POST body，customapi 通道切不了节点；兼容通道
# 借道 Homepage emby widget 的 Pause segments（api 模板
# "{url}/emby/{endpoint}?api_key={key}"，Pause endpoint 为
# "Sessions/{sessionId}/Playing/Pause"），把 {group,name} 编进 sessionId。
_OPENBOX_COMPAT_RE = re.compile(
    r"^/emby/Sessions/([^/]+)/Playing/Pause$")


def _openbox_compat_select(session_id, api_key):
    """兼容通道入口，返回 (状态码, 响应对象)，逻辑与 /openbox/select 共用。

    未配 HUB_TOKEN 拒绝写操作；api_key 须与 HUB_TOKEN 一致
    （compare_digest）；sessionId 须为 base64url(JSON {group,name})
    无填充，解码或字段不合规回 400。通过后走 openbox_select 的
    白名单 + PUT + 回读确认。
    """
    if not HUB_TOKEN:
        return 403, {"ok": False, "error":
                     "HUB_TOKEN 未配置，拒绝节点切换；"
                     "请在 hub.env 设置 HUB_TOKEN 后重启应用"}
    if not hmac.compare_digest((api_key or "").encode("utf-8"),
                               HUB_TOKEN.encode("utf-8")):
        return 401, {"ok": False, "error": "api_key 缺失或无效"}
    try:
        raw = base64.b64decode(
            session_id + "=" * (-len(session_id) % 4),
            altchars=b"-_", validate=True)
        body = json.loads(raw.decode("utf-8"))
    except Exception:
        return 400, {"ok": False,
                     "error": "sessionId 不是 base64url(JSON {group,name})"}
    group = body.get("group") if isinstance(body, dict) else None
    name = body.get("name") if isinstance(body, dict) else None
    if not isinstance(group, str) or not group \
            or not isinstance(name, str) or not name:
        return 400, {"ok": False,
                     "error": "sessionId 须解码为 {group, name} 非空字符串"}
    return openbox_select(group, name)


# ---------- 路由注册（新增数据源在这里加） ----------
ROUTES = {
    "/openresty/stats": lambda: cached("openresty", openresty_stats),
    "/panel/stats": lambda: cached("panel", panel_stats, ttl=30),
    "/ugreen/stats": lambda: cached("ugreen", ugreen_stats, ttl=30),
    "/ikuai/stats": lambda: cached("ikuai", ikuai_stats, ttl=15),
    "/proxmox/stats": lambda: cached("proxmox", proxmox_stats, ttl=30),
    "/proxmox/raw": proxmox_raw,
    "/portainer/stats": lambda: cached("portainer", portainer_stats, ttl=30),
    "/peanut/stats": lambda: cached("peanut", peanut_stats, ttl=30),
    "/peanut/raw": peanut_raw,
    "/mp/subscribe-air": mp_subscribe_air,
    "/subscribe-air": mp_subscribe_air,
    "/lol/bilibili": lol_bilibili,
    "/openbox": openbox_stats,
    "/astro": lambda: cached("astro", astro_stats, ttl=300),
    "/holiday": lambda: cached("holiday", holiday_stats, ttl=3600),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path == "/health":
            return self._send(200, b"ok", "text/plain")
        producer = ROUTES.get(path)
        if producer is None:
            return self._json(404, {"error": f"unknown route: {path}"})
        # /openbox 连接明细含访问域名：配了 HUB_TOKEN 就必须带对令牌；
        # 未配时 GET 放行（建议配置，见 README），写操作在 do_POST 拒绝。
        if path == "/openbox" and HUB_TOKEN \
                and not _hub_token_authorized(self.headers):
            return self._json(401, {"error": "X-Hub-Token 缺失或无效"})
        try:
            self._json(200, producer())
        except Exception as e:  # 上游失败返回明确错误，不崩
            log(f"{path} failed: {e}")
            self._json(502, {"error": str(e)})

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        compat = _OPENBOX_COMPAT_RE.match(path)
        if compat:
            # Homepage emby Pause segments 兼容通道（见
            # _openbox_compat_select 注释）；api_key 由 widget key 注入
            query = urllib.parse.parse_qs(
                urllib.parse.urlsplit(self.path).query)
            code, obj = _openbox_compat_select(
                urllib.parse.unquote(compat.group(1)),
                (query.get("api_key") or [""])[0])
            if code != 200:
                log(f"/emby compat select failed: {obj.get('error')}")
            return self._json(code, obj)
        if path != "/openbox/select":
            return self._json(404, {"error": f"unknown route: {path}"})
        # 写操作不裸奔：未配 HUB_TOKEN 直接拒绝，配了必须带对令牌
        if not HUB_TOKEN:
            return self._json(403, {"ok": False, "error":
                                    "HUB_TOKEN 未配置，拒绝节点切换；"
                                    "请在 hub.env 设置 HUB_TOKEN 后重启应用"})
        if not _hub_token_authorized(self.headers):
            return self._json(401, {"ok": False,
                                    "error": "X-Hub-Token 缺失或无效"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 65536:
            return self._json(400, {"ok": False,
                                    "error": "请求体缺失或过大"})
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"ok": False, "error": "请求体不是 JSON"})
        group = body.get("group") if isinstance(body, dict) else None
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(group, str) or not group \
                or not isinstance(name, str) or not name:
            return self._json(400, {"ok": False,
                                    "error": "body 须为 {group, name} 非空字符串"})
        code, obj = openbox_select(group, name)
        if code != 200:
            log(f"/openbox/select {group} -> {name} failed: {obj.get('error')}")
        return self._json(code, obj)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        log(fmt % args)


if __name__ == "__main__":
    log(f"hub listening on :{PORT}, routes={sorted(ROUTES)}")
    log(f"openbox target={_OPENBOX_TARGET} "
        f"api_key={'set' if OPENBOX_API_KEY else 'empty'} "
        f"hub_token={'set' if HUB_TOKEN else 'empty'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
