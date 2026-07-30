from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

count = 0


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        global count
        length = int(self.headers.get("content-length", "0"))
        self.rfile.read(length)
        count += 1
        mode = os.getenv("QWEN_MOCK_MODE", "success")
        if mode == "fail" or (mode == "sequence" and count > 1):
            self.send_response(500)
            self.end_headers()
            return
        payload = {"id": "e2e", "object": "chat.completion", "choices": [{
            "index": 0, "message": {"role": "assistant", "content": json.dumps({
                "risk": True, "label": "夸大宣传", "reason": "mock result", "confidence": 0.99,
                "need_human_review": False, "evidence": []
            }, ensure_ascii=False)}, "finish_reason": "stop"}]}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
