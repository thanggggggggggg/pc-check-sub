"""The web server of the page. Only the browser of this PC can use it, and only with the secret in the address."""
import http.server
import secrets
import socketserver
import sys
import threading
import urllib.parse

from pc_check.page.app import GoTo, place_of
from pc_check.page.frame import BARS, HEAT_PAGES, RULES, SO_FAR, START_AGAIN

ONLY_HERE = "This page opens only on this PC."
THIS_PC = "127.0.0.1"
MOST_BYTES = 100000         # that a form can send
MOST_FIELDS = 100
IDLE_SECONDS = 30           # a browser can open a connection and send nothing


class Server(socketserver.ThreadingTCPServer):
    """Each connection has its own thread, so one that sends nothing never stops the others."""

    daemon_threads, block_on_close, request_queue_size = True, False, 64

    def __init__(self, app):
        super().__init__((THIS_PC, 0), Handler)     # 0: a free port
        self.app, self.secret, self.ended = app, secrets.token_urlsafe(24), threading.Event()
        self.host = "%s:%d" % (THIS_PC, self.server_address[1])
        self.address = "http://%s/%s/" % (self.host, self.secret)

    def start(self):
        threading.Thread(target=self.serve_forever, args=[0.1], name="web server", daemon=True).start()

    def handle_error(self, request, client_address):
        """A browser often closes a connection early. Anything else is a mistake of the app that has no page."""
        error = sys.exception()
        if not isinstance(error, OSError):
            print("The app made a mistake: %s. Stop it with Ctrl-C, and start it again." % place_of(error), flush=True)

    def close(self):
        self.shutdown()
        self.server_close()


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = IDLE_SECONDS
    server_version, sys_version = "PC-check", ""

    def do_GET(self):
        app = self.server.app
        self._answer({"": app.show, START_AGAIN: app.ask_start_again, SO_FAR: app.show_so_far,
                      **{address: lambda page=address: app.show_start_page(page) for address in HEAT_PAGES},
                      **{address: lambda page=page: app.show_bar(page) for page, address in BARS.items()}})

    def do_POST(self):
        fields = self._fields()
        app = self.server.app
        self._answer({name: lambda name=name: app.do(name, fields) for name in (*app.actions, *app.slow_actions)} if fields is not None else {})

    def _answer(self, pages):
        """Send the page of this address. An address that is not in 'pages' opens the next screen and changes nothing."""
        if self.headers.get("Host") != self.server.host:
            self._send(403, ONLY_HERE, "text/plain")
            return
        _, _, path = urllib.parse.urlsplit(self.path).path.partition("/")
        secret, _, name = path.partition("/")
        if not secrets.compare_digest(secret.encode("utf-8", "replace"), self.server.secret.encode("ascii")):
            self._send(404, self.server.app.old_link())
            return
        try:
            page = pages[name]() if name in pages else None
        except Exception as error:      # a page with the next step, and never a Python error text alone
            self._send(500, self.server.app.mistake(error))
            return
        try:
            if page and not isinstance(page, GoTo):
                self._send(200, page)
            else:
                self._send(303, "", place=(page or "").removeprefix("./"))
        finally:
            if page and page is self.server.app.last_page:      # it is sent, or nobody waits for it any more
                self.server.ended.set()

    def _fields(self):
        """What the form sent, or None if it cannot be read."""
        length = self.headers.get("Content-Length") or ""
        if not (length.isascii() and length.isdigit()) or int(length) > MOST_BYTES:
            return None
        try:
            return dict(urllib.parse.parse_qsl(self.rfile.read(int(length)).decode("utf-8", "replace"), keep_blank_values=True,
                                               max_num_fields=MOST_FIELDS))
        except ValueError:
            return None

    def _send(self, status, text, kind="text/html", place=""):
        body = text.encode("utf-8", "replace")
        self.send_response(status)
        if status == 303:
            self.send_header("Location", "/%s/%s" % (self.server.secret, place))
        for name, value in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", len(body)), ("Cache-Control", "no-store"),
                            ("Content-Security-Policy", RULES), ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff")):
            self.send_header(name, str(value))
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        """A request that is no normal one, for example with another method."""
        self.close_connection = True
        self._send(code, ONLY_HERE, "text/plain")

    def log_message(self, *_):
        """Say nothing: the address holds the secret."""
