"""One command launches two static sites and their shared loopback API."""
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import threading
import traceback
from urllib.parse import urlsplit

import desk
import copilot

HOSTS = ("127.0.0.1", "localhost")
CUSTOMER, OPS, API = 3000, 3001, 8000
ORIGINS = {f"http://{h}:{port}": port for h in HOSTS for port in (CUSTOMER, OPS, API)}


def dispatch(method, path, body, token, origin):
    route = method + " " + path
    if route in ("GET /api/queue", "POST /api/review", "POST /api/admin/run-sla",
                 "POST /api/admin/reset", "POST /api/claims", "POST /api/copilot"):
        desk.require(origin != CUSTOMER, "Staff endpoint.", 403)
    if route == "POST /api/copilot":
        with desk.transaction(False) as db:
            c = desk.current(db, body)
            desk.require(c["status"] in desk.rules.REVIEW, "Only open review files are eligible.")
            history = [x for x in desk.records(db, "claims")
                       if x["policy_no"] == c["policy_no"] and x["claim_id"] != c["claim_id"]]
            snapshot = copilot.Tools(c, desk.POLICIES[c["policy_no"]], desk.GARAGES.get(c["garage_id"]),
                                     history, desk.records(db, "events", c["claim_id"]))
        # Release the read transaction before any network call.
        return copilot.investigate(snapshot)
    with desk.transaction(method == "POST") as db:
        if route == "POST /api/admin/reset":
            return desk.reset(db)
        if route == "POST /api/admin/run-sla":
            return desk.sla(db, body["now"])
        if route == "POST /api/claims":
            return desk.file_claim(db, body)
        if route == "POST /api/policy":
            return desk.login(db, body)
        if route == "GET /api/queue":
            return desk.dashboard(db)
        if route == "POST /api/review":
            return desk.review(db, body)
        if route == "GET /api/me":
            return desk.dashboard(db, desk.session(db, token))
        if route in ("POST /api/preview", "POST /api/file"):
            return desk.file_claim(db, body, desk.session(db, token), path == "/api/preview")
        if route == "POST /api/respond":
            return desk.respond(db, body, desk.session(db, token))
        if route == "POST /api/logout":
            db.execute("DELETE FROM sessions WHERE token=?", (token,))
            return {"ok": True}
    raise desk.Problem("Unknown endpoint.", 404)


class Handler(BaseHTTPRequestHandler):
    def send(self, status, payload, mime="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        origin = self.headers.get("Origin")
        if origin in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; connect-src http://127.0.0.1:8000 http://localhost:8000; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def handle_request(self):
        try:
            port = self.server.server_port
            origin = self.headers.get("Origin")
            desk.require(self.headers.get("Host", "").split(":")[0] in HOSTS, "Local requests only.", 403)
            desk.require(not origin or origin in ORIGINS, "Unknown origin.", 403)
            if self.command == "OPTIONS":
                return self.send(204, b"")
            path = urlsplit(self.path).path
            if port in (CUSTOMER, OPS):
                site = "customer" if port == CUSTOMER else "ops"
                files = {"/": site+"/index.html", "/app.js": site+"/app.js",
                         "/shared.js": "shared.js", "/style.css": "style.css",
                         "/drive.svg": "drive.svg", "/logo.svg": "logo.svg"}
                desk.require(self.command == "GET" and path in files, "Not found.", 404)
                file = desk.ROOT / "web" / files[path]
                return self.send(200, file.read_bytes(), mimetypes.guess_type(file.name)[0])
            body = {}
            if self.command == "POST":
                desk.require(self.headers.get_content_type() == "application/json", "Send JSON.", 415)
                size = int(self.headers.get("Content-Length", "0"))
                desk.require(0 < size <= 250000, "Invalid body size.", 413)
                body = json.loads(self.rfile.read(size))
                desk.require(isinstance(body, dict), "Send a JSON object.")
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            self.send(200, dispatch(self.command, path, body, token, ORIGINS.get(origin)))
        except desk.Problem as exc:
            self.send(exc.code, {"error": str(exc)})
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            self.send(400, {"error": "Check the date and required fields."})
        except Exception:
            traceback.print_exc()
            self.send(500, {"error": "Something went wrong. Please retry."})

    do_GET = do_POST = do_OPTIONS = handle_request


def schedule(stop):
    while not stop.wait(3600):
        try:
            with desk.transaction() as db:
                desk.sla(db, desk.stamp(db))
        except Exception:
            traceback.print_exc()


def main():
    desk.init()
    stop = threading.Event()
    with ExitStack() as stack:
        for port, name in [(API, "API"), (CUSTOMER, "Customer"), (OPS, "Operations")]:
            server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", port), Handler))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            print(f"{name}  http://127.0.0.1:{port}", flush=True)
        threading.Thread(target=schedule, args=(stop,), daemon=True).start()
        try:
            while not stop.wait(1):
                pass
        except KeyboardInterrupt:
            stop.set()


if __name__ == "__main__":
    main()
