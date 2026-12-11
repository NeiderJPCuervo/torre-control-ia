"""Mide el modelo que está usando el agente y escribe una fila para la tabla comparativa.

    python3 scripts/comparar_modelos.py               mide los últimos 10 minutos
    python3 scripts/comparar_modelos.py --minutos 5
    python3 scripts/comparar_modelos.py --desde 1797000000   desde ese instante (epoch)

El atajo `make comparar` primero genera carga con Locust y luego llama a este script.
Consulta Prometheus (solo la biblioteca estándar) y agrupa por modelo:

- p50 y p95 de punta a punta, medidos en el servidor;
- tasa de error (las solicitudes bloqueadas por injection no son error);
- costo y tokens promedio por solicitud respondida;
- calidad: % de respuestas que aprueba el evaluador.

La calidad no tiene etiqueta de modelo (el evaluador no sabe quién respondió), así que solo
es confiable si en la ventana medida hubo un único modelo. El script avisa si no fue así.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PROMETHEUS = os.environ.get("PROMETHEUS_URL", "http://127.0.0.1:9090")
MODELO = "gen_ai_request_model"


def consultar(promql: str) -> dict[str, float]:
    """Ejecuta una consulta instantánea y devuelve {modelo: valor} (clave "" si no hay etiqueta)."""
    url = f"{PROMETHEUS}/api/v1/query?" + urllib.parse.urlencode({"query": promql})
    with urllib.request.urlopen(url, timeout=15) as respuesta:
        datos = json.load(respuesta)
    resultado: dict[str, float] = {}
    for serie in datos["data"]["result"]:
        valor = float(serie["value"][1])
        if valor == valor:  # descarta NaN (sin datos en la ventana)
            resultado[serie["metric"].get(MODELO, "")] = valor
    return resultado


def medir(minutos: int) -> list[dict[str, object]]:
    v = f"{minutos}m"
    total = consultar(f"sum by ({MODELO}) (increase(agente_solicitudes_total[{v}]))")
    errores = consultar(f'sum by ({MODELO}) (increase(agente_solicitudes_total{{resultado="error"}}[{v}]))')
    respondidas = consultar(f'sum by ({MODELO}) (increase(agente_solicitudes_total{{resultado="ok"}}[{v}]))')
    buckets = f'sum by ({MODELO}, le) (rate(agente_solicitud_duracion_seconds_bucket{{resultado="ok"}}[{v}]))'
    p50 = consultar(f"histogram_quantile(0.50, {buckets})")
    p95 = consultar(f"histogram_quantile(0.95, {buckets})")
    # El costo y los tokens se etiquetan con el modelo pedido y con el que respondió; se suman por el pedido.
    costo = consultar(f"sum by ({MODELO}) (increase(agente_costo_usd_total[{v}]))")
    tokens = consultar(f"sum by ({MODELO}) (increase(gen_ai_client_token_usage_sum[{v}]))")
    aprobadas = consultar(f'sum(increase(evaluador_respuestas_total{{veredicto="aprobada"}}[{v}]))')
    evaluadas = consultar(f"sum(increase(evaluador_respuestas_total[{v}]))")
    calidad = aprobadas.get("", 0) / evaluadas[""] if evaluadas.get("") else None

    filas = []
    for modelo, n in sorted(total.items(), key=lambda par: -par[1]):
        ok = respondidas.get(modelo, 0)
        filas.append(
            {
                "modelo": modelo,
                "solicitudes": n,
                "error": errores.get(modelo, 0) / n if n else 0,
                "p50_s": p50.get(modelo),
                "p95_s": p95.get(modelo),
                "costo_usd": costo.get(modelo, 0) / ok if ok else None,
                "tokens": tokens.get(modelo, 0) / ok if ok else None,
                "calidad": calidad if len(total) == 1 else None,
            }
        )
    return filas


def cifra(valor: object, formato: str) -> str:
    return "—" if valor is None else format(valor, formato)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minutos", type=int, default=10, help="ventana a medir (por defecto 10)")
    parser.add_argument("--desde", type=int, help="medir desde este instante (segundos epoch); gana a --minutos")
    args = parser.parse_args()
    if args.desde:
        args.minutos = max(1, math.ceil((time.time() - args.desde) / 60))
    try:
        filas = medir(args.minutos)
    except urllib.error.URLError as error:
        print(f"Prometheus no responde en {PROMETHEUS} ({error.reason}). ¿Está arriba? make arriba")
        return 1
    if not filas:
        print(f"No hubo solicitudes en los últimos {args.minutos} min. Genera carga: make trafico")
        return 1

    print(f"Últimos {args.minutos} min, medido en el servidor:\n")
    print("| Modelo | Solicitudes | Error | p50 | p95 | Costo por respuesta | Tokens por respuesta | Calidad |")
    print("|---|---|---|---|---|---|---|---|")
    for f in filas:
        print(
            f"| `{f['modelo']}` | {f['solicitudes']:.0f} | {cifra(f['error'], '.1%')} "
            f"| {cifra(f['p50_s'], '.2f')} s | {cifra(f['p95_s'], '.2f')} s "
            f"| {cifra(f['costo_usd'], '.5f')} USD | {cifra(f['tokens'], ',.0f')} | {cifra(f['calidad'], '.0%')} |"
        )
    if len(filas) > 1:
        print("\nHubo varios modelos en la ventana: la calidad no se puede separar por modelo.")
        print("Mide cada uno por separado (make calma, make ollama o make claude, y luego make comparar).")
    print("\nOjo: el p95 sale de los buckets del histograma (… 1 · 1,5 · 2 · 3 · 4 s …): es aproximado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
