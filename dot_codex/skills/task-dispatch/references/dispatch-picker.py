"""Serve a single read-only plan to the local Codex browser."""

import json
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def render(items):
    seen = set()
    for item in items:
        key = item["key"]
        if (
            not re.fullmatch(
                r"gh:[\w.-]+/[\w.-]+#[1-9][0-9]*|manual:[a-z0-9-]+", key, re.ASCII
            )
            or key in seen
        ):
            raise ValueError("invalid or duplicate key")
        seen.add(key)
        if item["status"] not in (
            "OK待ち",
            "追加候補",
            "未割当・追加候補",
            "承認済み",
            "判断待ち",
            "続行見込み",
        ):
            raise ValueError("invalid status")
        if item["kind"] not in ("research", "implementation"):
            raise ValueError("invalid kind")
        if type(item["rank"]) is not int or item["rank"] < 0:
            raise ValueError("invalid priority")
        for field in ("group", "task", "reason"):
            if not isinstance(item[field], str) or not item[field].strip():
                raise ValueError(field)
    if not seen:
        raise ValueError("empty plan")
    template = Path(__file__).with_name("picker.html").read_text()
    data = json.dumps(sorted(items, key=lambda item: item["rank"])).replace(
        "<", r"\u003c"
    )
    return template.replace("/*PLAN*/", data).encode()


def main():
    page = render(json.loads(Path(sys.argv[1]).read_text()))
    path = "/" + secrets.token_urlsafe(24)

    class Plan(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != path:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Plan) as server:
        server.timeout = 60
        print(f"http://127.0.0.1:{server.server_port}{path}", flush=True)
        server.handle_request()


if __name__ == "__main__":
    main()
