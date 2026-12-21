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
  POST /emby/play/{id}  Emby 继续观看直达播放：找 Emby web 会话发 PlayNow
                        （前端经 Emby 型 widget Pause 通道调用，segment=条目 id）
  GET /mp/subscribe-air MoviePilot 订阅下一集播出日期聚合（替代
                        mp-subscribe-air；旧路径 /subscribe-air 同样可用，
                        Homepage 聚合变量改指 hub 端口即可迁移）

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
  EMBY_URL    Emby 地址，默认 http://192.168.1.10:8096
  EMBY_API_KEY Emby API 密钥（继续观看直达播放 PlayNow 用，与 Homepage Emby widget 同一把）
  MP_URL      MoviePilot 地址，默认 http://192.168.1.10:3000
  MP_API_KEY  MoviePilot API Key（订阅播出聚合用，请求头 X-API-KEY）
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
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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



# ---------- Emby 继续观看直达播放 ----------
# Emby web 的 videoosd 播放页不接受条目参数（URL 里的 id/serverId
# 被忽略，只开一个空播放器），官方也没有能直达起播的 URL；唯一
# 可行是远程控制 PlayNow：前端先新开条目详情页让 web 会话上线
# （起播失败时也能手动点播，不卡在空播放器），再经订阅卡 index 4
# 的 Emby 型 widget Pause 通道 POST 到这里（segment = 条目 id，
# 可带 -续播ticks），hub 找 Emby web 会话发 PlayNow 起播。
#
# 1.0.12 修「又无法起播」：实测点击后 Emby Web 会话的
# SupportsRemoteControl 为 false（远程控制 WebSocket 未连上时
# Emby 就这么报），旧版把这类会话全过滤掉，永远回 409
# 「会话未上线」，前端重试 25 次后放弃。所以不再拿该字段过滤：
# 优先最近活跃的 web 会话照常发 PlayNow（官方传参：query 参数
# + PlayRequest JSON body，旧版只发 form body 可能被忽略），
# 发完轮询会话确认 NowPlayingItem 对上才回成功；没确认回 409
# 让前端继续重试重发，直到 web 端控制通道连上真正起播。
EMBY_URL = os.environ.get("EMBY_URL", "http://192.168.1.10:8096").rstrip("/")
EMBY_API_KEY = os.environ.get("EMBY_API_KEY", "")


class EmbyNoSession(Exception):
    pass


def _emby_request(method, path, form=None, json_body=None):
    if json_body is not None:
        body = json.dumps(json_body).encode()
        ctype = "application/json"
    elif form is not None:
        body = urllib.parse.urlencode(form).encode()
        ctype = "application/x-www-form-urlencoded"
    else:
        body, ctype = None, None
    req = urllib.request.Request(EMBY_URL + path, data=body, method=method)
    req.add_header("X-Emby-Token", EMBY_API_KEY)
    if ctype:
        req.add_header("Content-Type", ctype)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        text = resp.read().decode("utf-8", "ignore")
        return resp.status, json.loads(text) if text.strip() else None


def _emby_activity_ts(sess):
    raw = str(sess.get("LastActivityDate") or "")
    try:
        return datetime.fromisoformat(
            raw.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _emby_web_sessions(sessions):
    """可发 PlayNow 的 Emby web 会话，最近活跃优先。

    不看 SupportsRemoteControl：控制 WebSocket 没连上时它就是
    false，但会话本身是刚点开的那个 tab，命令要照发并靠确认
    闭环重试。只认带用户、能放 Video 的 web/浏览器会话，且
    最近 10 分钟活跃或明确可远程控制，避免误发到旧设备会话。
    """
    now_ts = time.time()
    web = []
    for s in sessions or []:
        if not s.get("Id") or not (s.get("UserId") or s.get("UserName")):
            continue
        if not re.search(r"web|chrome|safari|firefox|edge",
                         f"{s.get('Client') or ''} {s.get('DeviceName') or ''}",
                         re.I):
            continue
        playable = s.get("PlayableMediaTypes") or []
        if playable and "Video" not in playable:
            continue
        fresh = now_ts - _emby_activity_ts(s) <= 600
        if not fresh and s.get("SupportsRemoteControl") is not True:
            continue
        web.append(s)
    web.sort(key=lambda s: (
        now_ts - _emby_activity_ts(s) <= 600,
        s.get("SupportsRemoteControl") is True,
        _emby_activity_ts(s)), reverse=True)
    return web


def emby_sessions_debug():
    """脱敏会话清单，排查起播时看 web 会话状态，不含任何令牌。"""
    if not EMBY_API_KEY:
        raise RuntimeError("EMBY_API_KEY 未填")
    _, sessions = _emby_request("GET", "/emby/Sessions")
    out = []
    for s in sessions or []:
        now = s.get("NowPlayingItem") or {}
        out.append({
            "client": s.get("Client"), "device": s.get("DeviceName"),
            "user": s.get("UserName"),
            "supports_remote_control": s.get("SupportsRemoteControl"),
            "last_activity": s.get("LastActivityDate"),
            "now_playing": now.get("Name"), "now_playing_id": now.get("Id"),
            "play_state": s.get("PlayState"),
            "transcoding": s.get("TranscodingInfo"),
        })
    return out


def emby_item_debug(item_id):
    """只读诊断：条目媒体源编码 + 用户转码策略，不含路径与令牌。

    播放器能显示文件信息却加载不了播放文件时，用它区分直连/
    转码问题：编码、容器、码率、是否支持直连/转码、用户策略
    是否允许视频/音频转码与重封装。
    """
    if not EMBY_API_KEY:
        raise RuntimeError("EMBY_API_KEY 未填")
    _, sessions = _emby_request("GET", "/emby/Sessions")
    web = _emby_web_sessions(sessions)
    user_id = web[0].get("UserId") if web else None
    if user_id:
        _, item = _emby_request(
            "GET",
            f"/emby/Users/{user_id}/Items/{item_id}"
            "?Fields=MediaSources,MediaStreams")
    else:
        _, item = _emby_request(
            "GET",
            f"/emby/Items/{item_id}?Fields=MediaSources,MediaStreams")
    item = item or {}
    sources = []
    for src in item.get("MediaSources") or []:
        streams = []
        for st in src.get("MediaStreams") or []:
            streams.append({
                "type": st.get("Type"), "codec": st.get("Codec"),
                "profile": st.get("Profile"), "level": st.get("Level"),
                "bitrate": st.get("BitRate"),
                "width": st.get("Width"), "height": st.get("Height"),
                "channels": st.get("Channels"),
                "sample_rate": st.get("SampleRate"),
                "language": st.get("Language"),
            })
        sources.append({
            "container": src.get("Container"),
            "bitrate": src.get("Bitrate"), "size": src.get("Size"),
            "supports_direct_play": src.get("SupportsDirectPlay"),
            "supports_direct_stream": src.get("SupportsDirectStream"),
            "supports_transcoding": src.get("SupportsTranscoding"),
            "streams": streams,
        })
    policy = {}
    if user_id:
        try:
            _, user = _emby_request("GET", f"/emby/Users/{user_id}")
            p = (user or {}).get("Policy") or {}
            policy = {
                "video_transcoding":
                    p.get("EnableVideoPlaybackTranscoding"),
                "audio_transcoding":
                    p.get("EnableAudioPlaybackTranscoding"),
                "remuxing": p.get("EnablePlaybackRemuxing"),
                "remote_bitrate_limit": p.get("RemoteClientBitrateLimit"),
            }
        except Exception as e:
            policy = {"error": str(e)}
    return {"id": item.get("Id"), "name": item.get("Name"),
            "type": item.get("Type"), "sources": sources,
            "user_policy": policy}


# 1.0.13 修「文件信息正常但加载不了播放文件」：同条目同会话
# 45 秒内只发一次 PlayNow，期间前端重试只轮询确认、不重发。
# 1.0.14 修「播放信息很久才出来」：首发时会话 SupportsRemoteControl
# 常为 false，PlayNow 被 Emby 接受却没落到标签页；45 秒去重又挡住
# 重发，信息要等近一分钟才出现。改法：去重窗缩到 12 秒；首发时
# 会话不可控、之后变可控的，立即重发不等去重窗；确认轮询窗
# 8 秒缩到 3 秒，前端重试节奏从约 10 秒一轮提到约 5 秒一轮。
# NowPlayingItem 已对上时前面直接回 already-playing，不会重发
# 打断已开始的加载。
_emby_last_play = {}
_emby_last_play_lock = threading.Lock()
EMBY_RESEND_AFTER = 12


def emby_play(item_id, ticks=None):
    if not EMBY_API_KEY:
        raise RuntimeError("EMBY_API_KEY 未填")
    _, sessions = _emby_request("GET", "/emby/Sessions")
    web = _emby_web_sessions(sessions)
    if not web:
        raise EmbyNoSession("Emby web 会话未上线")
    for sess in web:
        now = sess.get("NowPlayingItem") or {}
        if str(now.get("Id") or "") == str(item_id):
            return {"ok": True, "action": "already-playing",
                    "item": str(item_id)}
    sess = web[0]
    # 去重：同条目同会话刚发过 PlayNow 就不再重发，只进确认轮询，
    # 给播放器留足加载流/转码的时间，不打断它。
    now_ts = time.time()
    with _emby_last_play_lock:
        last = _emby_last_play.get(str(item_id))
        # 首发时不可控、现在可控：上一条大概率丢了，立即重发
        remote_flipped = bool(
            last and len(last) > 2 and last[2] is not True
            and sess.get("SupportsRemoteControl") is True)
        already_sent = bool(
            last and last[1] == sess.get("Id")
            and now_ts - last[0] < EMBY_RESEND_AFTER
            and not remote_flipped)
    if already_sent:
        deadline = time.time() + 3
        while time.time() < deadline:
            time.sleep(0.5)
            try:
                _, sessions = _emby_request("GET", "/emby/Sessions")
            except Exception:
                continue
            for s in _emby_web_sessions(sessions):
                now = s.get("NowPlayingItem") or {}
                if str(now.get("Id") or "") == str(item_id):
                    log(f"emby play confirmed item={item_id} (dedupe)")
                    return {"ok": True, "action": "playnow",
                            "item": str(item_id)}
        raise EmbyNoSession("PlayNow 已发、播放器加载中，未确认起播")
    if not ticks and sess.get("UserId"):
        # 续播位置：前端没给就查条目 UserData 的 PlaybackPositionTicks
        try:
            _, item = _emby_request(
                "GET", f"/emby/Users/{sess['UserId']}/Items/{item_id}")
            ticks = ((item or {}).get("UserData") or {}).get(
                "PlaybackPositionTicks")
        except Exception:
            ticks = None
    ticks = int(ticks) if ticks else 0
    # 官方传参：ItemIds/PlayCommand/StartPositionTicks 在 query，
    # body 是 PlayRequest JSON。两边都给，兼容不同版本绑定方式。
    query = {"ItemIds": str(item_id), "PlayCommand": "PlayNow"}
    if ticks:
        query["StartPositionTicks"] = str(ticks)
    play_req = {
        "ItemIds": [int(item_id)] if str(item_id).isdigit() else [item_id],
        "PlayCommand": "PlayNow",
        "StartPositionTicks": ticks,
    }
    if sess.get("UserId"):
        play_req["ControllingUserId"] = sess["UserId"]
    status, _ = _emby_request(
        "POST",
        f"/emby/Sessions/{sess['Id']}/Playing?"
        + urllib.parse.urlencode(query),
        json_body=play_req)
    if status not in (200, 204):
        raise RuntimeError(f"Emby PlayNow failed: HTTP {status}")
    with _emby_last_play_lock:
        _emby_last_play[str(item_id)] = (
            time.time(), sess.get("Id"),
            sess.get("SupportsRemoteControl"))
    log(f"emby play item={item_id} client={sess.get('Client')} "
        f"device={sess.get('DeviceName')} "
        f"remote={sess.get('SupportsRemoteControl')} ticks={ticks}")
    # 确认闭环：等会话真正开始播这个条目才回成功；没确认回 409，
    # 前端会重试重发（控制通道晚连上时靠这轮轮询接住）。
    deadline = time.time() + 3
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            _, sessions = _emby_request("GET", "/emby/Sessions")
        except Exception:
            continue
        for s in _emby_web_sessions(sessions):
            now = s.get("NowPlayingItem") or {}
            if str(now.get("Id") or "") == str(item_id):
                log(f"emby play confirmed item={item_id}")
                return {"ok": True, "action": "playnow",
                        "item": str(item_id), "ticks": ticks}
    raise EmbyNoSession("PlayNow 已发但未确认起播，等待重试")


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
    "/emby/Sessions": lambda: [],
    "/emby/Items/Counts": lambda: {},
    "/emby/sessions-debug": emby_sessions_debug,
    "/mp/subscribe-air": mp_subscribe_air,
    "/subscribe-air": mp_subscribe_air,
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path == "/health":
            return self._send(200, b"ok", "text/plain")
        m = re.fullmatch(r"/emby/item-debug/([A-Za-z0-9]+)", path)
        if m:
            try:
                return self._json(200, emby_item_debug(m.group(1)))
            except Exception as e:
                log(f"{path} failed: {e}")
                return self._json(502, {"error": str(e)})
        producer = ROUTES.get(path)
        if producer is None:
            return self._json(404, {"error": f"unknown route: {path}"})
        try:
            self._json(200, producer())
        except Exception as e:  # 上游失败返回明确错误，不崩
            log(f"{path} failed: {e}")
            self._json(502, {"error": str(e)})

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        # 继续观看直达播放：segment = 条目 id[-续播ticks]
        m = re.fullmatch(
            r"/(?:emby/play|emby/Sessions)/([A-Za-z0-9]+)(?:-(\d+))?"
            r"(?:/Playing/Pause)?", path)
        if m and (path.startswith("/emby/play/")
                  or path.endswith("/Playing/Pause")):
            try:
                return self._json(200, emby_play(m.group(1), m.group(2)))
            except EmbyNoSession as e:
                return self._json(409, {"ok": False, "error": str(e)})
            except Exception as e:
                log(f"{path} failed: {e}")
                return self._json(502, {"ok": False, "error": str(e)})
        return self._json(404, {"error": f"unknown route: {path}"})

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
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
