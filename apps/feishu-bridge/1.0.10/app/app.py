#!/usr/bin/env python3
"""飞书桥接：长连接收消息 + HTTP 接口供星期五调用（发消息/写文档）。
凭证只从环境变量读：FEISHU_APP_ID / FEISHU_APP_SECRET / BRIDGE_TOKEN。
1.0.10 安全修复：/api 白名单、自动回复只认主人、令牌限流与审计、
请求体限大小、健康接口不漏信息。详见 README。
"""
import base64, hmac, json, os, re, threading, time
import urllib.request, urllib.error, urllib.parse, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from collections import deque

APP_ID = os.environ.get("FEISHU_APP_ID", "")
APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "")
BRIDGE_TOKEN = os.environ.get("BRIDGE_TOKEN", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OWNER_OPEN_ID = os.environ.get("OWNER_OPEN_ID", "")
BASE = "https://open.feishu.cn/open-apis"
MAX_BODY = 20 * 1024 * 1024          # 请求体上限 20MB（图片 base64 够用）
MAX_IMAGE = 10 * 1024 * 1024         # 解码后图片上限 10MB
AUTH_FAIL_LIMIT = 10                 # 同一来源 5 分钟内失败上限
AUTH_FAIL_WINDOW = 300

if not APP_ID or not APP_SECRET:
    raise SystemExit("FEISHU_APP_ID / FEISHU_APP_SECRET 未配置，拒绝启动")
if len(BRIDGE_TOKEN) < 16:
    raise SystemExit("BRIDGE_TOKEN 至少 16 位，拒绝以弱令牌启动")

inbox = deque(maxlen=200)
_seen_ids = deque(maxlen=500)
_seen_set = set()
_token = {"v": "", "exp": 0}
_token_lock = threading.Lock()
_fail_lock = threading.Lock()
_fails = {}  # client -> [失败时间戳]

def audit(client, method, path, result):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {client} {method} {path} -> {result}",
          flush=True)

def tenant_token():
    with _token_lock:
        if time.time() > _token["exp"] - 60:
            req = urllib.request.Request(BASE + "/auth/v3/tenant_access_token/internal",
                data=json.dumps({"app_id": APP_ID, "app_secret": APP_SECRET}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.load(r)
            if "tenant_access_token" not in d:
                raise RuntimeError(f"token exchange failed: code={d.get('code')}")
            _token["v"], _token["exp"] = d["tenant_access_token"], time.time() + d.get("expire", 7200)
        return _token["v"]

def api(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + tenant_token()})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"feishu api {path} HTTP {e.code}: "
                           f"{e.read().decode(errors='replace')[:500]}")

# ---- /api 透传白名单 -------------------------------------------------
# 只放行实际用到的 API 家族。DELETE 一律不放行（删文档/删节点走飞书客户端），
# 权限类接口（/permissions/）和鉴权类接口（/auth/）不放行，
# im/contact 只读（发消息走 /send）。内部便利接口不受此限。
_WRITE_PREFIXES = ("/docx/v1/", "/wiki/v2/", "/bitable/v1/", "/sheets/v2/",
                   "/sheets/v3/", "/drive/v1/medias/", "/drive/v1/files/")
_READ_PREFIXES = _WRITE_PREFIXES + ("/im/v1/", "/contact/v3/", "/drive/v1/")

def api_allowed(method, path):
    method = (method or "").upper()
    if method not in ("GET", "POST", "PATCH", "PUT"):
        return False
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
        return False
    if "\\" in path or any(ord(c) < 32 for c in path):
        return False
    pure = urllib.parse.urlsplit(path).path
    segments = [urllib.parse.unquote(s) for s in pure.split("/")]
    if any(s in ("..", ".") for s in segments):
        return False
    if "/permissions/" in pure or pure.startswith("/auth/"):
        return False
    prefixes = _READ_PREFIXES if method == "GET" else _WRITE_PREFIXES
    return pure.startswith(prefixes)

def gemini_reply(text):
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": "你是星期五，主人的个人助理。用中文简短回复：" + text}]}]}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    return d["candidates"][0]["content"]["parts"][0]["text"]

def on_message(data):
    try:
        m = data.event.message
        sender = data.event.sender.sender_id.open_id
        if m.message_id in _seen_set:      # 飞书重投去重
            return
        if len(_seen_ids) == _seen_ids.maxlen:
            _seen_set.discard(_seen_ids[0])
        _seen_ids.append(m.message_id)
        _seen_set.add(m.message_id)
        inbox.append({"ts": int(time.time()), "chat_id": m.chat_id, "chat_type": m.chat_type,
                      "message_id": m.message_id, "msg_type": m.message_type,
                      "content": m.content, "sender": sender})
        # 自动回复只认主人本人；未填 OWNER_OPEN_ID 时一律不自动回复
        if GEMINI_API_KEY and OWNER_OPEN_ID and sender == OWNER_OPEN_ID \
                and m.message_type == "text":
            text = json.loads(m.content).get("text", "")
            try:
                reply = gemini_reply(text)
            except Exception as e:
                print("gemini reply error:", e, flush=True)
                reply = "主人，自动回复暂时失败，稍后再试。"
            api("POST", "/im/v1/messages?receive_id_type=chat_id",
                {"receive_id": m.chat_id, "msg_type": "text",
                 "content": json.dumps({"text": reply}, ensure_ascii=False)})
    except Exception as e:
        print("inbox error", e, flush=True)

def ws_loop():
    import lark_oapi as lark
    handler = lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(on_message).build()
    cli = lark.ws.Client(APP_ID, APP_SECRET, event_handler=handler,
                         log_level=lark.LogLevel.WARNING)
    cli.start()

def q(v):
    return urllib.parse.quote(str(v), safe="")

class H(BaseHTTPRequestHandler):
    timeout = 30
    def log_message(self, *a):
        pass  # 审计日志走 audit()，不记录请求头
    def client_key(self):
        xff = self.headers.get("X-Forwarded-For", "")
        return xff.split(",")[0].strip() if xff else self.client_address[0]
    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def auth_ok(self):
        given = self.headers.get("Authorization", "")
        return hmac.compare_digest(given, "Bearer " + BRIDGE_TOKEN)
    def rate_limited(self, client):
        now = time.time()
        with _fail_lock:
            hits = [t for t in _fails.get(client, []) if now - t < AUTH_FAIL_WINDOW]
            _fails[client] = hits
            return len(hits) >= AUTH_FAIL_LIMIT
    def record_fail(self, client):
        with _fail_lock:
            _fails.setdefault(client, []).append(time.time())
    def handle_req(self, body):
        p = urllib.parse.urlsplit(self.path).path
        client = self.client_key()
        if p == "/health":
            return self.reply(200, {"ok": True})
        if self.rate_limited(client):
            audit(client, self.command, p, "429 rate-limited")
            return self.reply(429, {"error": "too many failed attempts"})
        if not self.auth_ok():
            self.record_fail(client)
            audit(client, self.command, p, "401")
            time.sleep(0.5)
            return self.reply(401, {"error": "unauthorized"})
        try:
            if p == "/inbox":
                return self.reply(200, {"messages": list(inbox)})
            if p == "/send":
                rid_type = body.get("receive_id_type", "chat_id")
                if rid_type not in ("chat_id", "open_id", "user_id", "union_id", "email"):
                    return self.reply(400, {"error": "bad receive_id_type"})
                r = api("POST", f"/im/v1/messages?receive_id_type={rid_type}",
                        {"receive_id": body["receive_id"], "msg_type": "text",
                         "content": json.dumps({"text": body["text"]}, ensure_ascii=False)})
                return self.reply(200, r)
            if p == "/doc/create":
                r = api("POST", "/docx/v1/documents", {"title": body["title"]})
                doc_id = r["data"]["document"]["document_id"]
                if body.get("text"):
                    api("POST", f"/docx/v1/documents/{q(doc_id)}/blocks/{q(doc_id)}/children",
                        {"children": [{"block_type": 2, "text": {"elements": [
                            {"text_run": {"content": body["text"]}}]}}], "index": -1})
                owner = body.get("owner_open_id") or OWNER_OPEN_ID
                if owner:
                    api("POST", f"/drive/v1/permissions/{q(doc_id)}/members/transfer_owner?type=docx",
                        {"member_type": "openid", "member_id": owner})
                return self.reply(200, {"document_id": doc_id,
                                        "url": f"https://feishu.cn/docx/{doc_id}"})
            if p == "/api":
                method, path = body.get("method", "GET"), body.get("path", "")
                if not api_allowed(method, path):
                    audit(client, self.command, f"/api {method} "
                          f"{urllib.parse.urlsplit(str(path)).path}", "403 not-allowlisted")
                    return self.reply(403, {"error": "api path not allowlisted"})
                audit(client, self.command,
                      f"/api {method.upper()} {urllib.parse.urlsplit(path).path}", "ok")
                return self.reply(200, api(method.upper(), path, body.get("body")))
            if p == "/wiki/spaces":
                return self.reply(200, api("GET", "/wiki/v2/spaces?page_size=50"))
            if p == "/wiki/nodes":
                return self.reply(200, api("GET",
                    f"/wiki/v2/spaces/{q(body['space_id'])}/nodes?page_size=50"))
            if p == "/wiki/create":
                node = api("POST", f"/wiki/v2/spaces/{q(body['space_id'])}/nodes",
                           {"obj_type": "docx",
                            "parent_node_token": body.get("parent_node_token", ""),
                            "node_type": "origin", "title": body.get("title", "未命名")})
                doc_id = node["data"]["node"]["obj_token"]
                if body.get("text"):
                    api("POST", f"/docx/v1/documents/{q(doc_id)}/blocks/{q(doc_id)}/children",
                        {"children": [{"block_type": 2, "text": {"elements": [
                            {"text_run": {"content": body["text"]}}]}}], "index": -1})
                return self.reply(200, {"document_id": doc_id,
                                        "url": f"https://feishu.cn/docx/{doc_id}",
                                        "node_token": node["data"]["node"]["node_token"]})
            if p == "/wiki/move":
                return self.reply(200, api("POST",
                    f"/wiki/v2/spaces/{q(body['space_id'])}/nodes/move_docs_to_wiki",
                    {"parent_wiki_token": body.get("parent_node_token", ""),
                     "obj_type": "docx", "obj_token": body["document_id"]}))
            if p == "/doc/image":
                doc_id = body["document_id"]
                raw = base64.b64decode(body["image_base64"], validate=True)
                if len(raw) > MAX_IMAGE:
                    return self.reply(413, {"error": "image too large"})
                fname = re.sub(r'[^A-Za-z0-9._-]', "_",
                               os.path.basename(str(body.get("filename", "image.png"))))[:100] \
                        or "image.png"
                # step 1: create empty image block
                blk = api("POST", f"/docx/v1/documents/{q(doc_id)}/blocks/{q(doc_id)}/children",
                          {"children": [{"block_type": 27, "image": {}}],
                           "index": body.get("index", -1)})
                block_id = blk["data"]["children"][0]["block_id"]
                # step 2: upload media to the image block
                boundary = uuid.uuid4().hex
                parts = []
                for name, val in [("file_name", fname), ("parent_type", "docx_image"),
                                  ("parent_node", block_id), ("size", str(len(raw))),
                                  ("extra", json.dumps({"drive_route_token": doc_id}))]:
                    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                                 f"name=\"{name}\"\r\n\r\n{val}\r\n".encode())
                parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                             f"name=\"file\"; filename=\"{fname}\"\r\n"
                             f"Content-Type: application/octet-stream\r\n\r\n".encode()
                             + raw + b"\r\n")
                parts.append(f"--{boundary}--\r\n".encode())
                req = urllib.request.Request(BASE + "/drive/v1/medias/upload_all",
                    data=b"".join(parts),
                    headers={"Authorization": "Bearer " + tenant_token(),
                             "Content-Type": f"multipart/form-data; boundary={boundary}"})
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        up = json.load(r)
                except urllib.error.HTTPError as e:
                    raise RuntimeError(f"upload HTTP {e.code}: "
                                       f"{e.read().decode(errors='replace')[:500]}")
                if up.get("code") != 0:
                    raise RuntimeError(f"upload failed: {up}")
                token = up["data"]["file_token"]
                # step 3: bind image to block
                r = api("PATCH", f"/docx/v1/documents/{q(doc_id)}/blocks/{q(block_id)}",
                        {"replace_image": {"token": token}})
                return self.reply(200, {"block_id": block_id, "file_token": token, "result": r})
            if p == "/doc/append":
                doc_id = body["document_id"]
                r = api("POST", f"/docx/v1/documents/{q(doc_id)}/blocks/{q(doc_id)}/children",
                        {"children": [{"block_type": 2, "text": {"elements": [
                            {"text_run": {"content": body["text"]}}]}}], "index": -1})
                return self.reply(200, r)
            return self.reply(404, {"error": "not found"})
        except Exception as e:
            audit(client, self.command, p, f"500 {type(e).__name__}")
            return self.reply(500, {"error": str(e)})
    def do_GET(self):
        self.handle_req({})
    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return self.reply(400, {"error": "bad content-length"})
        if n < 0 or n > MAX_BODY:
            return self.reply(413, {"error": "body too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, UnicodeDecodeError):
            return self.reply(400, {"error": "bad json"})
        if not isinstance(body, dict):
            return self.reply(400, {"error": "body must be an object"})
        self.handle_req(body)

if __name__ == "__main__":
    threading.Thread(target=ws_loop, daemon=True).start()
    print("feishu-bridge 1.0.10 on :8767", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", 8767), H)
    server.daemon_threads = True
    server.serve_forever()
