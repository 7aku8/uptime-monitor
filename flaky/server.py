"""Mały serwis testowy, który losowo bywa online (200) albo offline (503).

Służy do demonstracji monitoringu — uptime-monitor odpytuje go tak samo jak
każdy inny target i co jakiś czas wykrywa go jako DOWN.

Prawdopodobieństwo "zdrowej" odpowiedzi sterujemy zmienną UP_PROBABILITY
(domyślnie 0.6 = ~60% szans na 200).
"""

import os
import random
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UP_PROBABILITY = float(os.environ.get("UP_PROBABILITY", "0.6"))
PORT = int(os.environ.get("PORT", "8000"))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if random.random() < UP_PROBABILITY:
            body = b"ok\n"
            self.send_response(200)
        else:
            body = b"service unavailable\n"
            self.send_response(503)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        # Krótszy log niż domyślny.
        print("flaky %s -> %s" % (self.path, args[1] if len(args) > 1 else "?"))


if __name__ == "__main__":
    print(f"flaky service start na :{PORT} (UP_PROBABILITY={UP_PROBABILITY})")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
