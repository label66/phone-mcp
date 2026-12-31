#!/usr/bin/env python3
"""Phone sandbox MCP client: long-polls the Cloudflare relay, executes file tools
inside the sandbox workspace only. Stdlib only. Run: python3 phone.py <relay_base_url_with_secret>
Example: python3 phone.py https://phone-mcp.xxx.workers.dev/<SECRET>
"""
import json, os, sys, time, urllib.request, urllib.error

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else os.environ.get("RELAY", "")
if not BASE:
    for _p in [os.path.join(os.path.dirname(os.path.abspath(__file__)), "relay.txt"), "relay.txt", "MobileMCP/relay.txt"]:
        if os.path.exists(_p):
            BASE = open(_p).read().strip().rstrip("/"); break
ROOT = os.path.realpath(os.environ.get("WORKSPACE", os.getcwd()))

TOOLS = [
    {"name": "list_files", "description": "List files in a directory inside the phone sandbox workspace",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "Relative directory path, default ."}}}},
    {"name": "read_file", "description": "Read a text file inside the phone sandbox workspace",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "write_file", "description": "Write (overwrite) a text file inside the phone sandbox workspace",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}},
    {"name": "edit_file", "description": "Replace exact text in a file inside the phone sandbox workspace",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}, "required": ["path", "old_text", "new_text"]}},
]

def safe(path):
    p = os.path.realpath(os.path.join(ROOT, path or "."))
    if p != ROOT and not p.startswith(ROOT + os.sep):
        raise ValueError("path escapes workspace")
    return p

def call_tool(name, args):
    if name == "list_files":
        p = safe(args.get("path", "."))
        items = sorted(os.listdir(p))
        return "\n".join(("[dir] " if os.path.isdir(os.path.join(p, i)) else "") + i for i in items) or "(empty)"
    if name == "read_file":
        with open(safe(args["path"]), encoding="utf-8", errors="replace") as f:
            return f.read()[:100000]
    if name == "write_file":
        p = safe(args["path"]); os.makedirs(os.path.dirname(p) or ROOT, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f: f.write(args["content"])
        return f"wrote {len(args['content'])} chars to {args['path']}"
    if name == "edit_file":
        p = safe(args["path"])
        s = open(p, encoding="utf-8").read()
        if args["old_text"] not in s: raise ValueError("old_text not found")
        open(p, "w", encoding="utf-8").write(s.replace(args["old_text"], args["new_text"], 1))
        return f"edited {args['path']}"
    raise ValueError(f"unknown tool {name}")

def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        pv = (msg.get("params") or {}).get("protocolVersion", "2025-03-26")
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": pv, "capabilities": {"tools": {}},
            "serverInfo": {"name": "phone-sandbox", "version": "1.0.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        try:
            text = call_tool(params.get("name"), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}

def http(path, data=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "phone-mcp/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        body = r.read()
        return r.status, json.loads(body) if body else None

def main():
    if not BASE:
        print("usage: python3 phone.py <relay_base_url_with_secret>"); sys.exit(1)
    print(f"rikkahub-mcp online, workspace={ROOT}, relay={BASE.rsplit('/',1)[0]}/***", flush=True)
    while True:
        try:
            status, item = http("/poll")
            if status == 204 or not item:
                continue
            result = handle(item["msg"])
            if result is not None:
                http("/result", {"id": item["id"], "result": result})
            print("handled", item["msg"].get("method"), flush=True)
        except KeyboardInterrupt:
            print("stopped"); break
        except Exception as e:
            print("retry:", e, flush=True); time.sleep(3)

if __name__ == "__main__":
    main()
