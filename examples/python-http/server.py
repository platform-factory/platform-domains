"""Run a small local HTTP example or exercise it once on a private loopback port."""

import argparse
import json
import threading
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"/": b"Hello, World!", "/healthz": b"Healthy"}.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        if not getattr(self.server, "quiet", False):
            super().log_message(*args)


def check():
    results = {}
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.quiet = True
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            for path, status, expected in (
                ("/", 200, b"Hello, World!"),
                ("/healthz", 200, b"Healthy"),
                ("/missing", 404, None),
            ):
                connection = HTTPConnection(*server.server_address, timeout=3)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    body = response.read()
                    if response.status != status or (expected is not None and body != expected):
                        raise RuntimeError(f"Unexpected response for {path}: HTTP {response.status}")
                    results[path] = response.status
                finally:
                    connection.close()
        finally:
            server.shutdown()
            thread.join()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="test a temporary local server and exit")
    parser.add_argument("--host", default="127.0.0.1", help="listen address when running continuously")
    args = parser.parse_args()
    if args.check:
        print(json.dumps(check()))
    else:
        with ThreadingHTTPServer((args.host, 8080), Handler) as server:
            print(f"Serving http://{args.host}:8080/ (Ctrl-C to stop)", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
