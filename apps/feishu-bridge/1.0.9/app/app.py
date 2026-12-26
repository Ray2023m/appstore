#!/usr/bin/env python3
"""飞书桥接：长连接收消息 + 内网 HTTP 接口供星期五调用（发消息/写文档）。
凭证只从环境变量读：FEISHU_APP_ID / FEISHU_APP_SECRET / BRIDGE_TOKEN。
"""
import base64, json, os, threading, time, urllib.request, urllib.error, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from collections import deque

APP_ID = os.environ["FEISHU_APP_ID"]
APP_SECRET = os.environ["FEISHU_APP_SECRET"]
BRIDGE_TOKEN = os.environ["BRIDGE_TOKEN"]
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OWNER_OPEN_ID = os.environ.get("OWNER_OPEN_ID", "")
BASE = "https://open.feishu.cn/open-apis"
inbox = deque(maxlen=200)
_token = {"v": "", "exp": 0}

def api(method, path, body=None):
    if time.time() > _token["exp"] - 60:
        req = urllib.request.Request(BASE + "/auth/v3/tenant_access_token/internal",
            data=json.dumps({"app_id": APP_ID, "app_secret": APP_SECRET}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.load(r)
        if "tenant_access_token" not in d: raise RuntimeError(f"token exchange failed: {d}")
        _token["v"], _token["exp"] = d["tenant_access_token"], time.time() + d.get("expire", 7200)
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + _token["v"]})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"feishu api {path} HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")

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
        inbox.append({"ts": int(time.time()), "chat_id": m.chat_id, "chat_type": m.chat_type,
                      "message_id": m.message_id, "msg_type": m.message_type,
                      "content": m.content, "sender": data.event.sender.sender_id.open_id})
        if GEMINI_API_KEY and m.message_type == "text":
            text = json.loads(m.content).get("text", "")
            try:
                reply = gemini_reply(text)
            except Exception as e:
                reply = f"主人，自动回复失败：{e}"
            api("POST", "/im/v1/messages?receive_id_type=chat_id",
                {"receive_id": m.chat_id, "msg_type": "text",
                 "content": json.dumps({"text": reply}, ensure_ascii=False)})
    except Exception as e:
        print("inbox error", e, flush=True)

def ws_loop():
    import lark_oapi as lark
    handler = lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(on_message).build()
    cli = lark.ws.Client(APP_ID, APP_SECRET, event_handler=handler, log_level=lark.LogLevel.INFO)
    cli.start()

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def handle_req(self, body):
        p = self.path
        if p == "/health":
            return self.reply(200, {"ok": True, "inbox": len(inbox)})
        if self.headers.get("Authorization") != "Bearer " + BRIDGE_TOKEN:
            return self.reply(401, {"error": "unauthorized"})
        try:
            if p == "/inbox":
                return self.reply(200, {"messages": list(inbox)})
            if p == "/send":
                rid_type = body.get("receive_id_type", "chat_id")
                r = api("POST", f"/im/v1/messages?receive_id_type={rid_type}",
                        {"receive_id": body["receive_id"], "msg_type": "text",
                         "content": json.dumps({"text": body["text"]}, ensure_ascii=False)})
                return self.reply(200, r)
            if p == "/doc/create":
                r = api("POST", "/docx/v1/documents", {"title": body["title"]})
                doc_id = r["data"]["document"]["document_id"]
                if body.get("text"):
                    api("POST", f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                        {"children": [{"block_type": 2, "text": {"elements": [
                            {"text_run": {"content": body["text"]}}]}}], "index": -1})
                owner = body.get("owner_open_id") or OWNER_OPEN_ID
                if owner:
                    api("POST", f"/drive/v1/permissions/{doc_id}/members/transfer_owner?type=docx",
                        {"member_type": "openid", "member_id": owner})
                return self.reply(200, {"document_id": doc_id, "url": f"https://feishu.cn/docx/{doc_id}"})
            if p == "/api":
                return self.reply(200, api(body.get("method", "GET"), body["path"], body.get("body")))
            if p == "/wiki/spaces":
                return self.reply(200, api("GET", "/wiki/v2/spaces?page_size=50"))
            if p == "/wiki/nodes":
                return self.reply(200, api("GET", f"/wiki/v2/spaces/{body['space_id']}/nodes?page_size=50"))
            if p == "/wiki/create":
                node = api("POST", f"/wiki/v2/spaces/{body['space_id']}/nodes",
                           {"obj_type": "docx", "parent_node_token": body.get("parent_node_token", ""),
                            "node_type": "origin", "title": body.get("title", "未命名")})
                doc_id = node["data"]["node"]["obj_token"]
                if body.get("text"):
                    api("POST", f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                        {"children": [{"block_type": 2, "text": {"elements": [
                            {"text_run": {"content": body["text"]}}]}}], "index": -1})
                return self.reply(200, {"document_id": doc_id,
                                        "url": f"https://feishu.cn/docx/{doc_id}",
                                        "node_token": node["data"]["node"]["node_token"]})
            if p == "/wiki/move":
                return self.reply(200, api("POST", f"/wiki/v2/spaces/{body['space_id']}/nodes/move_docs_to_wiki",
                    {"parent_wiki_token": body.get("parent_node_token", ""),
                     "obj_type": "docx", "obj_token": body["document_id"]}))
            if p == "/doc/image":
                doc_id = body["document_id"]
                raw = base64.b64decode(body["image_base64"])
                fname = body.get("filename", "image.png")
                # step 1: create empty image block
                blk = api("POST", f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                          {"children": [{"block_type": 27, "image": {}}],
                           "index": body.get("index", -1)})
                block_id = blk["data"]["children"][0]["block_id"]
                # step 2: upload media to the image block
                boundary = uuid.uuid4().hex
                parts = []
                for name, val in [("file_name", fname), ("parent_type", "docx_image"),
                                  ("parent_node", block_id), ("size", str(len(raw))),
                                  ("extra", json.dumps({"drive_route_token": doc_id}))]:
                    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode())
                parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode() + raw + b"\r\n")
                parts.append(f"--{boundary}--\r\n".encode())
                req = urllib.request.Request(BASE + "/drive/v1/medias/upload_all",
                    data=b"".join(parts),
                    headers={"Authorization": "Bearer " + _token["v"],
                             "Content-Type": f"multipart/form-data; boundary={boundary}"})
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        up = json.load(r)
                except urllib.error.HTTPError as e:
                    raise RuntimeError(f"upload HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")
                if up.get("code") != 0:
                    raise RuntimeError(f"upload failed: {up}")
                token = up["data"]["file_token"]
                # step 3: bind image to block
                r = api("PATCH", f"/docx/v1/documents/{doc_id}/blocks/{block_id}",
                        {"replace_image": {"token": token}})
                return self.reply(200, {"block_id": block_id, "file_token": token, "result": r})
            if p == "/doc/append":
                doc_id = body["document_id"]
                r = api("POST", f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                        {"children": [{"block_type": 2, "text": {"elements": [
                            {"text_run": {"content": body["text"]}}]}}], "index": -1})
                return self.reply(200, r)
            return self.reply(404, {"error": "not found"})
        except Exception as e:
            return self.reply(500, {"error": str(e)})
    def do_GET(self): self.handle_req({})
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.handle_req(json.loads(self.rfile.read(n) or b"{}"))

if __name__ == "__main__":
    threading.Thread(target=ws_loop, daemon=True).start()
    print("feishu-bridge on :8767", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8767), H).serve_forever()
