#!/usr/bin/env python3
"""MoviePilot 订阅播出日期聚合服务。

Homepage 的 customapi widget 地址写死在 services.yaml，无法按订阅列表
动态拼 tmdb_id。本服务在服务端完成聚合：拉订阅列表 -> 逐部拉季排期
（电视剧）/ 媒体详情（电影）-> 返回合并后的 JSON 数组，Homepage 只读
这一个接口。MoviePilot API key 只存在于本服务的环境变量，不进浏览器。

纯标准库，无第三方依赖。环境变量：
  MP_URL      MoviePilot 地址，如 http://10.10.10.10:3000
  MP_API_KEY  MoviePilot API key（请求头 X-API-KEY）
  PORT        监听端口，默认 8765
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MP_URL = os.environ.get("MP_URL", "http://10.10.10.10:3000").rstrip("/")
MP_API_KEY = os.environ.get("MP_API_KEY", "")
PORT = int(os.environ.get("PORT", "8765"))
CACHE_TTL = int(os.environ.get("CACHE_TTL", "600"))
TIMEOUT = float(os.environ.get("MP_TIMEOUT", "15"))

_cache = {"at": 0.0, "data": None}
_cache_lock = threading.Lock()


def log(msg):
    print(f"[mp-aggregator] {msg}", file=sys.stderr, flush=True)


def mp_get(path, query=None):
    """GET MoviePilot 接口，返回解析后的 JSON。失败抛异常。"""
    url = MP_URL + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={
        "X-API-KEY": MP_API_KEY,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def unwrap_list(payload):
    """兼容根数组 / {data:[...]} / {data:{list:[...]}} 等形状，取列表。"""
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


def unwrap_obj(payload):
    """兼容 {data:{...}} / 根对象，取对象。"""
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, dict):
            return data
        return payload
    return None


def as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def target_episode(sub):
    """目标集 = 首个缺集。

    note 若为已收集集号列表，按 App 逻辑取范围内首个空槽；
    否则退回 completed_episode + 1。
    """
    total = as_int(sub.get("total_episode"))
    completed = as_int(sub.get("completed_episode"))
    start = max(as_int(sub.get("start_episode"), 1), 1)
    note = sub.get("note")
    if isinstance(note, list) and note and all(
            isinstance(n, int) or (isinstance(n, str) and n.isdigit())
            for n in note):
        collected = {int(n) for n in note}
        upper = total if total > 0 else (max(collected) + 1)
        # note 只是最近收集窗口而非全集，从 completed+1 起找首个空槽
        for ep in range(max(start, completed + 1), upper + 1):
            if ep not in collected:
                return ep
        return None  # 范围内已齐
    ep = completed + 1
    if total > 0 and ep > total:
        return None
    return ep


def aggregate_one(sub):
    """聚合单部订阅；任何失败只让本部日期为空，不影响其他。"""
    media_id = str(sub.get("media_id") or sub.get("tmdbid")
                   or sub.get("tmdb_id") or "")
    stype = str(sub.get("type") or "")
    season = as_int(sub.get("season"), 1) or 1
    total = as_int(sub.get("total_episode"))
    completed = as_int(sub.get("completed_episode"))
    lack = sub.get("lack_episode")
    lack = as_int(lack) if lack is not None else max(total - completed, 0)
    item = {
        "media_id": media_id,
        "name": sub.get("name") or sub.get("title") or "",
        "type": stype,
        "season": season if stype == "电视剧" else None,
        "next_episode": None,
        "next_air_date": None,
        "release_date": None,
    }
    if not media_id:
        return item
    try:
        if stype == "电视剧":
            if lack <= 0:
                return item
            ep = target_episode(sub)
            item["next_episode"] = ep
            if ep is None:
                return item
            payload = mp_get("/api/v1/tmdb/{}/{}".format(
                urllib.parse.quote(media_id, safe=""), season))
            episodes = unwrap_list(payload) or []
            for e in episodes:
                if isinstance(e, dict) and as_int(e.get("episode_number"), -1) == ep:
                    air = e.get("air_date")
                    item["next_air_date"] = str(air)[:10] if air else None
                    break
        elif stype == "电影":
            payload = mp_get(
                "/api/v1/media/" + urllib.parse.quote(media_id, safe=""),
                query={"media_source": sub.get("media_source") or "themoviedb",
                       "type_name": "电影"})
            detail = unwrap_obj(payload) or {}
            release = detail.get("release_date")
            item["release_date"] = str(release)[:10] if release else None
    except Exception as exc:  # 单部失败容错
        log(f"aggregate failed for {item['name']!r} ({media_id}): {exc}")
    return item


def aggregate():
    payload = mp_get("/api/v1/subscribe/list")
    subs = unwrap_list(payload)
    if subs is None:
        raise ValueError("subscribe/list 返回形状无法识别")
    subs = [s for s in subs if isinstance(s, dict)]
    if not subs:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(subs))) as pool:
        return list(pool.map(aggregate_one, subs))


def subscribe_air():
    """带 600 秒缓存；上游失败时有旧缓存则返回旧缓存。"""
    now = time.time()
    with _cache_lock:
        if _cache["data"] is not None and now - _cache["at"] < CACHE_TTL:
            return _cache["data"]
    try:
        data = aggregate()
    except Exception:
        with _cache_lock:
            if _cache["data"] is not None:
                log("upstream failed, serving stale cache")
                return _cache["data"]
        raise
    with _cache_lock:
        _cache["at"] = time.time()
        _cache["data"] = data
    return data


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/health"):
            self._send_json(200, {"status": "ok"})
        elif path == "/subscribe-air":
            try:
                self._send_json(200, subscribe_air())
            except Exception as exc:
                log(f"/subscribe-air failed: {exc}")
                self._send_json(502, {"error": "moviepilot upstream failed"})
        else:
            self._send_json(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        log("%s - %s" % (self.address_string(), fmt % args))


def main():
    if not MP_API_KEY:
        log("警告: MP_API_KEY 未设置，MoviePilot 请求大概率 401")
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log(f"listening on 0.0.0.0:{PORT}, MP_URL={MP_URL}, cache={CACHE_TTL}s")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
