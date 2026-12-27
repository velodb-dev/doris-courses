"""Docker authorization on a dedicated three-course host, including terminal starts."""

from http.server import BaseHTTPRequestHandler
import json
import re
import socket
import socketserver
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from environments import PROBE, STATE, docker, owner


def request_uri(request):
    # Engine serializes RequestUri, while the plugin API docs also show RequestURI.
    return request.get("RequestUri") or request["RequestURI"]


def allowed(request, state=STATE):
    if request["RequestMethod"] != "POST":
        return True
    path = unquote(urlsplit(request_uri(request)).path)
    match = re.fullmatch(r"(?:/v[0-9.]+)?/containers/([^/]+)/(?:start|restart|unpause)", path)
    if not match:
        return True
    # Docker Compose often sends a short or full ID instead of the container name.
    # The inspect request is a read, so it cannot recursively trigger this rule.
    details = docker("container", "inspect", "--format",
                     '{{.Name}}|{{index .Config.Labels "com.docker.compose.project"}}',
                     "--", match[1])
    kernel = owner(*details.split("|", 1))
    if kernel is None:
        return True
    active = json.loads(state.read_text()) if state.exists() else {}
    return active.get("kernel") == kernel and active.get("phase") in ("starting", "running")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # No Docker request headers or payloads in learner logs.

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 16 * 1024 * 1024:
                raise ValueError("Invalid size")
            request = json.loads(self.rfile.read(size)) if size else {}
            if self.path == "/Plugin.Activate":
                result = {"Implements": ["authz"]}
            elif self.path == "/AuthZPlugin.AuthZRes":
                result = {"Allow": True}
            elif self.path == "/AuthZPlugin.AuthZReq":
                if request_uri(request) == PROBE:
                    result = {"Allow": False, "Msg": "course guard active"}
                else:
                    result = {"Allow": allowed(request), "Msg": "Start this course on the course outline first."}
            else:
                result = {"Allow": False}
        except Exception:
            result = {"Allow": False, "Msg": "Cannot verify course state."}
        body = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    # systemd owns the socket. Only the engine connects, the helper runs as workshop.
    with socketserver.ThreadingUnixStreamServer("", Handler, bind_and_activate=False) as server:
        server.socket.close()
        server.socket = socket.socket(fileno=3)
        server.serve_forever()
