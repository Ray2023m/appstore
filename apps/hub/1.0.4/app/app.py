#!/usr/bin/env python3
"""hub — 家里数据聚合服务。

把各数据源聚合成简单 JSON 接口供 Homepage customapi widget 读取。
按模块分路由，新增数据源时加一个模块函数并在 ROUTES 注册即可。

当前模块：
  GET /openresty/stats  OpenResty 网站统计（经 1Panel 面板 API /api/v2/websites/search）
  GET /ugreen/stats     绿联 NAS 状态（官方访问令牌 OpenCLI）
  GET /ikuai/stats      iKuai 路由器状态（4.0 API 令牌）
  GET /health           健康检查

纯标准库，无第三方依赖。环境变量：
  PANEL_URL   1Panel 面板地址，默认 http://127.0.0.1:8080
  PANEL_API_KEY 1Panel 面板 API Key（必填，左下角用户→用户信息→API 接口→详情）
  PORT        监听端口，默认 8766
  CACHE_TTL   结果缓存秒数，默认 300
  UGREEN_URL  绿联 NAS 地址，默认 https://192.168.1.10:9443
  UGREEN_API_TOKEN  绿联官方访问令牌（桌面端绿联云→个人中心→本地账号→访问与授权→访问令牌创建，勾任务监控只读）
  IKUAI_URL   iKuai 地址，默认 http://192.168.1.1
  IKUAI_API_TOKEN  iKuai 4.0 个人 API 令牌
"""
import hashlib
import hmac
import json
import os
import ssl
import struct
import sys
import threading
import time
import urllib.error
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


# ---------- 模块：OpenResty ----------
def openresty_stats():
    # POST /api/v2/websites/search，返回 data.{total,items[]}
    # items 含 status（Running/Stopped）、sslExpireDate（ISO 时间）
    result = panel_api("POST", "/websites/search",
                       {"page": 1, "pageSize": 500, "name": "",
                        "order": "null", "orderBy": "created_at"})
    items = result.get("items", []) if isinstance(result, dict) else []
    total = len(items)
    running = sum(1 for i in items if str(i.get("status", "")).lower() == "running")
    # 证书到期取最早的一张
    expires = []
    for i in items:
        raw = i.get("sslExpireDate")
        if raw:
            try:
                expires.append(datetime.fromisoformat(raw.replace("Z", "+00:00")))
            except ValueError:
                pass
    ssl_expire = ""
    ssl_days = None
    if expires:
        soonest = min(expires)
        ssl_expire = soonest.strftime("%Y-%m-%d")
        ssl_days = (soonest - datetime.now(timezone.utc)).days
    return {
        "total": total,
        "running": running,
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
    req.add_header("User-Agent", "hub/1.0.4")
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


# ---------- 路由注册（新增数据源在这里加） ----------
ROUTES = {
    "/openresty/stats": lambda: cached("openresty", openresty_stats),
    "/ugreen/stats": lambda: cached("ugreen", ugreen_stats, ttl=30),
    "/ikuai/stats": lambda: cached("ikuai", ikuai_stats, ttl=15),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path == "/health":
            return self._send(200, b"ok", "text/plain")
        producer = ROUTES.get(path)
        if producer is None:
            return self._json(404, {"error": f"unknown route: {path}"})
        try:
            self._json(200, producer())
        except Exception as e:  # 上游失败返回明确错误，不崩
            log(f"{path} failed: {e}")
            self._json(502, {"error": str(e)})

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
