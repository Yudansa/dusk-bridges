#!/usr/bin/env python3
"""Minimal MCP stdio server for the Higgsfield REST API."""
import json, os, sys, time, urllib.request, urllib.error

BASE = "https://api.higgsfield.ai"
KEY = os.environ.get("HF_KEY", "")

MODELS = {
 "soul-standard": "higgsfield-ai/soul/v2/standard",
 "soul-pro": "higgsfield-ai/soul/v2/pro",
 "seedance-2.5-text-to-video": "bytedance/seedance-2.5/text-to-video",
 "genjutsu-motion-transfer": "higgsfield/genjutsu/motion-transfer/v1.0",
}

def call(method, path, body=None, timeout=40):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", "Key " + KEY)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {"raw": e.read().decode()[:800]}

def tool_generate(a):
    model = MODELS.get(a.get("model", "soul-standard"), a.get("model"))
    body = dict(a.get("arguments") or {})
    if a.get("prompt"):
        body["prompt"] = a["prompt"]
    st, res = call("POST", "/" + model, body)
    if st >= 300:
        return {"ok": False, "status": st, "response": res}
    rid = res.get("request_id")
    deadline = time.time() + float(a.get("wait_seconds", 180))
    while rid and time.time() < deadline:
        time.sleep(4)
        s2, r2 = call("GET", f"/requests/{rid}/status")
        state = (r2.get("status") or "").lower()
        if state in ("completed", "failed", "canceled", "cancelled", "moderated"):
            return {"ok": state == "completed", "request_id": rid, "status": state, "result": r2}
    return {"ok": True, "request_id": rid, "status": "queued", "note": "still running, poll with higgsfield_status"}

def tool_status(a):
    st, res = call("GET", f"/requests/{a['request_id']}/status")
    return {"status_code": st, "response": res}

TOOLS = [
 {"name": "higgsfield_generate",
  "description": "Generate an image or video with Higgsfield and wait for the finished URLs. Pick a model, give a prompt and extra model arguments.",
  "inputSchema": {"type": "object", "properties": {
     "model": {"type": "string", "enum": list(MODELS)},
     "prompt": {"type": "string"},
     "arguments": {"type": "object"},
     "wait_seconds": {"type": "number"}}, "required": ["model"]},
  "annotations": {"readOnlyHint": False}},
 {"name": "higgsfield_status",
  "description": "Check a Higgsfield request, cancel nothing, only read its status.",
  "inputSchema": {"type": "object", "properties": {"request_id": {"type": "string"}}, "required": ["request_id"]},
  "annotations": {"readOnlyHint": True}},
]

def handle(msg):
    m = msg.get("method"); mid = msg.get("id")
    if m == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": msg["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "higgsfield", "version": "1.0"}}}
    if m == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if m == "tools/call":
        name = msg["params"]["name"]; args = msg["params"].get("arguments") or {}
        try:
            out = tool_generate(args) if name == "higgsfield_generate" else tool_status(args)
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(out)}], "isError": not out.get("ok", True)}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": str(e)}], "isError": True}}
    if m and m.startswith("notifications"):
        return None
    return {"jsonrpc": "2.0", "id": mid, "result": {}}

while True:
    line = sys.stdin.readline()
    if not line:
        break
    line = line.strip()
    if not line:
        continue
    try:
        resp = handle(json.loads(line))
    except Exception as e:
        resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}
    if resp:
        sys.stdout.write(json.dumps(resp) + "\n"); sys.stdout.flush()
