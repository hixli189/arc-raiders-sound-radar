"""
Mobil radar sunucusu: PC ses yakalar, telefon WiFi üzerinden radarı izler.
Aynı ağda telefonda tarayıcıda http://PC_IP:8765 açın.
"""
from __future__ import annotations

import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional


def _get_local_ip() -> str:
    """PC'nin yerel ağ IP adresini döndürür (192.168.x.x)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _make_handler(get_state: Callable[[], dict]) -> type:
    """State döndüren fonksiyona göre HTTP handler sınıfı oluşturur."""
    base = os.path.dirname(os.path.abspath(__file__))
    html_path = os.path.join(base, "mobile_radar.html")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # Sessiz mod

        def do_GET(self):
            if self.path == "/" or self.path == "/index.html":
                self._serve_html(html_path)
            elif self.path == "/state" or self.path == "/state/":
                self._serve_state(get_state)
            else:
                self.send_error(404)

        def _serve_html(self, path: str):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))
            except FileNotFoundError:
                self.send_error(404)
            except Exception as e:
                self.send_error(500, str(e))

        def _serve_state(self, get_state: Callable[[], dict]):
            try:
                state = get_state()
                body = json.dumps(state, ensure_ascii=False)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))
            except Exception as e:
                self.send_error(500, str(e))

    return Handler


def start_radar_server(
    port: int,
    get_state: Callable[[], dict],
) -> Optional[tuple]:
    """
    Arka planda HTTP sunucusu başlatır.
    get_state: her /state isteğinde çağrılır, dict döner.
    Döner: (server, thread) veya None. Kapanışta server.shutdown() çağır.
    """
    handler = _make_handler(get_state)
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    except OSError:
        return None
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    return (server, server_thread)
