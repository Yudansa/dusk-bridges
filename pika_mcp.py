#!/usr/bin/env python3
"""Minimal MCP stdio server for the Pika API."""
import json, os, sys, time, urllib.request, urllib.error

BASE = "https://api.dev.pika.art"
KEY = os.environ.get("PIKA_API_KEY", "")

def call(method, path, body=None, timeout=40):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("X-API-Key", KEY)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {"raw": e.read().decode()[:800]}

def tool_balance(_):
    return call("GET", "/billing/balance")[1]

def tool_job(a):
    return call("GET", "/v1/media/jobs/" + a["request_id"])[1]

def tool_generate(a):
    path = "/v1/media/%s" % a["endpoint"].strip("/")
    st, res = call("POST", path, a.get("payload") or {})
    if st >= 300:
        return {"ok": False, "status": st, "response": res}
    jid = res.get("id") or res.get("request_id")
    deadline = time.time() + float(a.get("wait_seconds", 300))
    while jid and time.time() < deadline:
        time.sleep(5)
        _, j = call("GET", "/v1/media/jobs/" + jid)
        state = (j.get("status") or "").lower()
        if state in ("completed", "failed", "canceled", "cancelled", "moderated"):
            return {"ok": state == "completed", "job": j}
    return {"ok": True, "job_id": jid, "status": "queued", "note": "still running, poll with pika_job"}

TOOLS = [
 {"name": "pika_generate",
  "description": "Submit a Pika media generation and wait for the finished URL. Give the endpoint path after /v1/media/, for example bytedance/seedance-2.5/text-to-video, plus the payload the model expects.",
  "inputSchema": {"type": "object", "properties": {
    "endpoint": {"type": "string"},
    "payload": {"type": "object"},
    "wait_seconds": {"type": "number"}}, "required": ["endpoint"]},
  "annotations": {"readOnlyHint": False}},
 {"name": "pika_job",
  "description": "Read one Pika job: status, output URL and cost.",
  "inputSchema": {"type": "object", "properties": {"request_id": {"type": "string"}}, "required": ["request_id"]},
  "annotations": {"readOnlyHint": True}},
 {"name": "pika_balance",
  "description": "Read the Pika org balance in micro-USD.",
  "inputSchema": {"type": "object", "properties": {}},
  "annotations": {"readOnlyHint": True}},
]

def handle(msg):
    m = msg.get("method"); mid = msg.get("id")
    if m == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": msg["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "pika", "version": "1.0"}}}
    if m == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if m == "tools/call":
        name = msg["params"]["name"]; args = msg["params"].get("arguments") or {}
        try:
            out = {"pika_generate": tool_generate, "pika_job": tool_job, "pika_balance": tool_balance}[name](args)
            ok = out.get("ok", True) if isinstance(out, dict) else True
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(out)}], "isError": not ok}}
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
