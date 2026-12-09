"""Receptor de alertas para pruebas locales y para el CI.

Grafana le envía las notificaciones del contact point "torre-alertas" (tipo webhook).
Guarda las últimas en memoria y escribe una línea por alerta en el log, así ves
qué llegó sin crear cuentas en ningún servicio:

    docker compose logs -f receptor-alertas

Rutas:
    POST /alertas   lo que envía Grafana (JSON)
    GET  /alertas   últimas notificaciones recibidas, de la más vieja a la más nueva
    GET  /salud     200 si está vivo

Solo usa la biblioteca estándar de Python.
"""

from __future__ import annotations

import argparse
import json
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_CUERPO = 1_000_000  # bytes; una notificación normal pesa unos pocos KB
recibidas: deque[dict] = deque(maxlen=200)
candado = threading.Lock()


def resumir(notificacion: dict) -> list[str]:
    """Una línea legible por alerta de la notificación."""
    lineas = []
    for alerta in notificacion.get("alerts", []):
        etiquetas = alerta.get("labels", {})
        anotaciones = alerta.get("annotations", {})
        # Una alerta resuelta trae la descripción de cuando estaba disparada: no se muestra.
        detalle = anotaciones.get("description", "") if alerta.get("status") == "firing" else ""
        lineas.append(
            f"{alerta.get('status', '?').upper():8} {etiquetas.get('alertname', '?')}"
            f" [{etiquetas.get('severidad', '-')}] {detalle}".rstrip()
        )
    return lineas or [f"notificación sin alertas: {notificacion.get('title', '')}"]


class Receptor(BaseHTTPRequestHandler):
    server_version = "receptor-alertas"

    def _responder(self, codigo: int, cuerpo: object) -> None:
        datos = json.dumps(cuerpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self) -> None:
        if self.path == "/salud":
            self._responder(200, {"estado": "ok"})
        elif self.path == "/alertas":
            with candado:
                self._responder(200, list(recibidas))
        else:
            self._responder(404, {"error": "ruta desconocida"})

    def do_POST(self) -> None:
        if self.path != "/alertas":
            self._responder(404, {"error": "ruta desconocida"})
            return
        largo = int(self.headers.get("Content-Length") or 0)
        if not 0 < largo <= MAX_CUERPO:
            self._responder(413, {"error": "cuerpo vacío o demasiado grande"})
            return
        try:
            notificacion = json.loads(self.rfile.read(largo))
        except json.JSONDecodeError:
            self._responder(400, {"error": "JSON inválido"})
            return
        with candado:
            recibidas.append(notificacion)
        for linea in resumir(notificacion):
            print(linea, flush=True)
        self._responder(200, {"recibida": True})

    def log_message(self, formato: str, *args: object) -> None:
        """Sin log de acceso: solo interesan las alertas."""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--puerto", type=int, default=8080)
    args = parser.parse_args()
    servidor = ThreadingHTTPServer(("0.0.0.0", args.puerto), Receptor)
    print(f"receptor de alertas escuchando en :{args.puerto}", flush=True)
    servidor.serve_forever()


if __name__ == "__main__":
    main()
