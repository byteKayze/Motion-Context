#!/usr/bin/env python3
"""Real subprocess MCP-wire tests. Python only required for this test utility."""
import argparse
import base64
import json
import queue
import subprocess
import tempfile
import threading
from pathlib import Path

class Wire:
    def __init__(self, exe, root, era):
        self.proc = subprocess.Popen([str(exe), "--root", str(root)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.messages = queue.Queue()
        self.era = era
        self.id = 0
        self.meta = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "motion-wire-test", "version": "1.0"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        def read():
            for line in self.proc.stdout:
                try:
                    self.messages.put(json.loads(line))
                except json.JSONDecodeError:
                    self.messages.put(AssertionError(f"non-JSON stdout: {line[:100]!r}"))
            self.messages.put(EOFError("server stdout closed"))
        threading.Thread(target=read, daemon=True).start()

    def send(self, payload):
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params=None, *, inline=None):
        self.id += 1
        val = {"jsonrpc": "2.0", "id": self.id, "method": method}
        if inline if inline is not None else self.era == "inline":
            params = dict(params or {}, _meta=self.meta)
        if params is not None:
            val["params"] = params
        self.send(val)
        while True:
            result = self.messages.get(timeout=60)
            if isinstance(result, Exception):
                raise result
            assert result["jsonrpc"] == "2.0", result
            if result.get("id") == self.id:
                return result
            # Progress / log notifications may legitimately intervene.
            assert "id" not in result, result

    def initialize(self):
        if self.era == "legacy":
            r = self.request("initialize", {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "motion-wire-test", "version": "1.0"},
            })["result"]
            assert r["protocolVersion"] == "2025-11-25", r
            assert "tools" in r["capabilities"], r
            assert "resultType" not in r, r
            self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        else:
            r = self.request("server/discover", {})["result"]
            assert "2026-07-28" in r["supportedVersions"], r
            assert "tools" in r["capabilities"], r
            assert r["resultType"] == "complete", r

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=10)
        assert self.proc.returncode == 0, self.proc.stderr.read()

def assert_blocks(r, expect_image=False):
    result = r["result"]
    assert not result.get("isError"), r
    saw_text = saw_png = False
    for block in result["content"]:
        if block["type"] == "text":
            assert isinstance(block["text"], str), block
            saw_text = True
        elif block["type"] == "image":
            assert block["mimeType"] == "image/png", block["mimeType"]
            png = base64.b64decode(block["data"], validate=True)
            assert png.startswith(b"\x89PNG\r\n\x1a\n")
            assert png[12:16] == b"IHDR"
            saw_png = True
        else:
            raise AssertionError(block["type"])
    assert saw_text, result
    if expect_image:
        assert saw_png, result

def run(exe, root, era, calls):
    w = Wire(exe, root, era)
    try:
        w.initialize()
        p = w.request("ping", {})
        assert "result" in p, p
        r = w.request("tools/list", {})
        tools = r["result"]["tools"]
        assert tools, r
        assert len({x["name"] for x in tools}) == len(tools)
        assert all(x["inputSchema"]["type"] == "object" for x in tools)
        # 2026-07-28 removes ping (SEP-2575); pre-init ping is only backwards compatibility.
        post_list_ping = w.request("ping", {})
        if era == "inline":
            assert post_list_ping.get("error", {}).get("code") == -32601, post_list_ping
        else:
            assert "result" in post_list_ping, post_list_ping
        if era == "inline":
            assert r["result"]["resultType"] == "complete", r
        else:
            assert "resultType" not in r["result"], r
        # The method is valid, but the tool is not.
        r = w.request("tools/call", {"name": "__missing_tool__", "arguments": {}})
        assert "error" in r or r.get("result", {}).get("isError"), r
        # Malformed params: a known tool must not accept non-object arguments.
        r = w.request("tools/call", {"name": tools[0]["name"], "arguments": []})
        assert "error" in r or r.get("result", {}).get("isError"), r
        # Validate continuation cursor handling.
        r = w.request("tools/list", {"cursor": "invalid"})
        assert "error" in r, r
        for raw_call in calls:
            call = json.loads(json.dumps(raw_call).replace("$ERA", era))
            r = w.request("tools/call", {"name": call["name"], "arguments": call.get("arguments", {})})
            if call.get("expect_error"):
                assert r.get("result", {}).get("isError"), r
            else:
                assert_blocks(r, call.get("expect_image", False))
            if era == "inline" and "result" in r:
                assert r["result"]["resultType"] == "complete", r
        assert "result" in w.request("tools/list", {}), "server did not recover after errors"
        print(f"PASS {era}: initialize/discover, version-specific ping, list, unknown tool, malformed params, cursor, {len(calls)} tool calls; {[t['name'] for t in tools]}")
    finally:
        w.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--calls", type=Path, help="JSON array of actual tool calls, optionally with expect_image or expect_error")
    options = parser.parse_args()
    exe = options.binary.resolve()
    calls = json.loads(options.calls.read_text(encoding="utf-8")) if options.calls else []
    invalid = subprocess.run([str(exe)], capture_output=True, timeout=5)
    assert invalid.returncode != 0 and not invalid.stdout, invalid
    if options.root:
        for era in ("legacy", "inline"):
            run(exe, options.root.resolve(), era, calls)
    else:
        with tempfile.TemporaryDirectory() as root:
            for era in ("legacy", "inline"):
                run(exe, Path(root), era, calls)

if __name__ == "__main__":
    main()
