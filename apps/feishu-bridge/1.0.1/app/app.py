#!/usr/bin/env python3
"""飞书桥接：长连接收消息 + 内网 HTTP 接口供星期五调用（发消息/写文档）。
凭证只从环境变量读：FEISHU_APP_ID / FEISHU_APP_SECRET / BRIDGE_TOKEN。
"""
import json, os, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from collections import deque

APP_ID = os.environ["FEISHU_APP_ID"]
APP_SECRET = os.environ["FEISHU_APP_SECRET"]
BRIDGE_TOKEN = os.environ["BRIDGE_TOKEN"]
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
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def on_message(data):
    try:
        m = data.event.message
        inbox.append({"ts": int(time.time()), "chat_id": m.chat_id, "chat_type": m.chat_type,
                      "message_id": m.message_id, "msg_type": m.message_type,
                      "content": m.content, "sender": data.event.sender.sender_id.open_id})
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
                return self.reply(200, {"document_id": doc_id, "url": f"https://feishu.cn/docx/{doc_id}"})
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
