"""Genera los dashboards de Grafana como código.

Edita este archivo (no el JSON) y vuelve a generar:

    python observabilidad/grafana/generar.py

Grafana recarga los JSON de dashboards/ al reiniciar el contenedor de
observabilidad (o en unos segundos si cambia el archivo).

Por qué ventanas de 1m: los datos llegan cada 10 s, y así los paneles reaccionan
rápido cuando inyectas fallas. Los indicadores de SLO usan todo el rango elegido.
"""

from __future__ import annotations

import json
from pathlib import Path

CARPETA = Path(__file__).parent / "dashboards"
PROM = {"type": "prometheus", "uid": "prometheus"}
TEMPO = {"type": "tempo", "uid": "tempo"}
LOKI = {"type": "loki", "uid": "loki"}
SERVICIO = 'service_name="agente-ferreteria"'

# Consultas reutilizadas (PromQL).
TOTAL_1M = f"sum(rate(agente_solicitudes_total{{{SERVICIO}}}[1m]))"
ERRORES_1M = f'(sum(rate(agente_solicitudes_total{{{SERVICIO},resultado="error"}}[1m])) or vector(0))'
EVALUADOR = 'service_name="evaluador"'


def p(n: float, metrica: str, por: str = "le", ventana: str = "1m", filtro: str = SERVICIO) -> str:
    return f"histogram_quantile({n}, sum by ({por}) (rate({metrica}_bucket{{{filtro}}}[{ventana}])))"


class Lienzo:
    """Acomoda paneles en la grilla de 24 columnas de Grafana."""

    def __init__(self) -> None:
        self.paneles: list[dict] = []
        self.x = self.y = self.alto_fila = 0

    def agregar(self, panel: dict, ancho: int, alto: int) -> None:
        if self.x + ancho > 24:
            self.x, self.y, self.alto_fila = 0, self.y + self.alto_fila, 0
        panel["id"] = len(self.paneles) + 1
        panel["gridPos"] = {"x": self.x, "y": self.y, "w": ancho, "h": alto}
        self.paneles.append(panel)
        self.x += ancho
        self.alto_fila = max(self.alto_fila, alto)

    def fila(self, titulo: str) -> None:
        if self.x:
            self.x, self.y, self.alto_fila = 0, self.y + self.alto_fila, 0
        self.agregar({"type": "row", "title": titulo, "collapsed": False, "panels": []}, 24, 1)


def umbrales(*pasos: tuple[float | None, str]) -> dict:
    return {"mode": "absolute", "steps": [{"value": v, "color": c} for v, c in pasos]}


def stat(titulo: str, expr: str, unidad: str, descripcion: str, decimales: int = 2, colores=None) -> dict:
    return {
        "type": "stat",
        "title": titulo,
        "description": descripcion,
        "datasource": PROM,
        "targets": [{"refId": "A", "datasource": PROM, "expr": expr, "instant": True}],
        "fieldConfig": {
            "defaults": {
                "unit": unidad,
                "decimals": decimales,
                "thresholds": colores or umbrales((None, "blue")),
                "color": {"mode": "thresholds"},
            },
            "overrides": [],
        },
        "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background", "graphMode": "none"},
    }


def serie(titulo: str, consultas: list[tuple[str, str]], unidad: str, descripcion: str, limite: float | None = None):
    panel = {
        "type": "timeseries",
        "title": titulo,
        "description": descripcion,
        "datasource": PROM,
        "targets": [
            {"refId": chr(65 + i), "datasource": PROM, "expr": expr, "legendFormat": leyenda}
            for i, (expr, leyenda) in enumerate(consultas)
        ],
        "fieldConfig": {
            "defaults": {"unit": unidad, "custom": {"fillOpacity": 10, "lineWidth": 2, "showPoints": "never"}},
            "overrides": [],
        },
        "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
    }
    if limite is not None:
        panel["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"] = {"mode": "dashed"}
        panel["fieldConfig"]["defaults"]["thresholds"] = umbrales((None, "transparent"), (limite, "red"))
    return panel


def tablero(uid: str, titulo: str, descripcion: str, lienzo: Lienzo, etiquetas: list[str]) -> dict:
    return {
        "uid": uid,
        "title": titulo,
        "description": descripcion,
        "tags": ["torre-control-ia", *etiquetas],
        "timezone": "browser",
        "refresh": "10s",
        "time": {"from": "now-30m", "to": "now"},
        "schemaVersion": 39,
        "editable": True,
        "graphTooltip": 1,
        "links": [
            {"title": "Visión general", "type": "link", "url": "/d/torre-vision-general"},
            {"title": "Costos (FinOps)", "type": "link", "url": "/d/torre-costos"},
        ],
        "panels": lienzo.paneles,
    }


def vision_general() -> dict:
    lz = Lienzo()
    lz.fila("Señales doradas y SLO")
    lz.agregar(stat("Solicitudes/min", f"{TOTAL_1M} * 60", "none", "Ritmo actual de solicitudes de chat.", 1), 4, 4)
    lz.agregar(
        stat(
            "Tasa de error",
            f"{ERRORES_1M} / {TOTAL_1M}",
            "percentunit",
            "Solicitudes que terminaron en error (503) en el último minuto. Alerta sugerida: > 5 %.",
            colores=umbrales((None, "green"), (0.01, "orange"), (0.05, "red")),
        ),
        4,
        4,
    )
    lz.agregar(
        stat(
            "Latencia p95",
            p(0.95, "agente_solicitud_duracion_seconds"),
            "s",
            "El 95 % de las solicitudes tarda menos que esto. Objetivo: < 3 s.",
            colores=umbrales((None, "green"), (2.5, "orange"), (3, "red")),
        ),
        4,
        4,
    )
    lz.agregar(
        stat(
            "Disponibilidad",
            f'1 - ((sum(increase(agente_solicitudes_total{{{SERVICIO},resultado="error"}}[$__range])) or vector(0))'
            f" / sum(increase(agente_solicitudes_total{{{SERVICIO}}}[$__range])))",
            "percentunit",
            "SLO de disponibilidad: solicitudes sin error en el rango elegido. Objetivo: ≥ 99 %.",
            colores=umbrales((None, "red"), (0.99, "green")),
        ),
        4,
        4,
    )
    lz.agregar(
        stat(
            "Bajo 3 s",
            f'sum(increase(agente_solicitud_duracion_seconds_bucket{{{SERVICIO},le="3"}}[$__range]))'
            f" / sum(increase(agente_solicitud_duracion_seconds_count{{{SERVICIO}}}[$__range]))",
            "percentunit",
            "SLO de latencia: solicitudes que tardaron menos de 3 s en el rango elegido. Objetivo: ≥ 95 %.",
            colores=umbrales((None, "red"), (0.95, "green")),
        ),
        4,
        4,
    )
    lz.agregar(
        stat(
            "Injection",
            f"sum(increase(agente_injection_detectado_total{{{SERVICIO}}}[$__range])) or vector(0)",
            "none",
            "Intentos de prompt injection bloqueados en el rango elegido, antes de llamar al modelo.",
            0,
            umbrales((None, "purple")),
        ),
        4,
        4,
    )

    lz.fila("Tráfico, errores y latencia")
    lz.agregar(
        serie(
            "Solicitudes por resultado",
            [(f"sum by (resultado) (rate(agente_solicitudes_total{{{SERVICIO}}}[1m])) * 60", "{{resultado}}")],
            "none",
            "Solicitudes por minuto: ok, bloqueada (injection) o error.",
        ),
        12,
        8,
    )
    lz.agregar(
        serie(
            "Latencia de punta a punta",
            [
                (p(0.50, "agente_solicitud_duracion_seconds"), "p50"),
                (p(0.95, "agente_solicitud_duracion_seconds"), "p95"),
                (p(0.99, "agente_solicitud_duracion_seconds"), "p99"),
            ],
            "s",
            "Percentiles de la duración de /chat. La línea roja es el objetivo del SLO (3 s).",
            limite=3,
        ),
        12,
        8,
    )
    lz.agregar(
        serie(
            "Llamadas a herramientas",
            [
                (
                    "sum by (gen_ai_tool_name, estado) "
                    f"(rate(agente_herramienta_llamadas_total{{{SERVICIO}}}[1m])) * 60",
                    "{{gen_ai_tool_name}} · {{estado}}",
                )
            ],
            "none",
            "Por minuto. 'error' es una falla técnica; 'error_negocio' es, por ejemplo, falta de stock.",
        ),
        12,
        8,
    )
    lz.agregar(
        serie(
            "Latencia del modelo y pasos",
            [
                (p(0.95, "gen_ai_client_operation_duration_seconds"), "p95 por llamada al modelo"),
                (
                    f"sum(rate(agente_pasos_sum{{{SERVICIO}}}[5m])) / sum(rate(agente_pasos_count{{{SERVICIO}}}[5m]))",
                    "pasos promedio por solicitud",
                ),
            ],
            "short",
            "Cuánto tarda cada llamada al modelo y cuántas llamadas necesita una respuesta.",
        ),
        12,
        8,
    )

    lz.fila("Calidad de respuestas (evaluador)")
    lz.agregar(
        stat(
            "Calidad",
            f'sum(increase(evaluador_respuestas_total{{{EVALUADOR},veredicto="aprobada"}}[$__range]))'
            f" / sum(increase(evaluador_respuestas_total{{{EVALUADOR}}}[$__range]))",
            "percentunit",
            "SLO de calidad: respuestas que pasaron las tres revisiones del evaluador "
            "(cita la fuente, cifras fieles a las herramientas, sin datos internos). Objetivo: ≥ 90 %.",
            1,
            umbrales((None, "red"), (0.9, "green")),
        ),
        4,
        8,
    )
    lz.agregar(
        stat(
            "Bloqueos injustos",
            f'(sum(increase(evaluador_bloqueos_total{{{EVALUADOR},veredicto="probable_falso_positivo"}}[$__range]))'
            f" or vector(0)) / sum(increase(evaluador_bloqueos_total{{{EVALUADOR}}}[$__range]))",
            "percentunit",
            "Estimación de falsos positivos del detector de injection: bloqueos que, según la segunda "
            "opinión del evaluador, eran preguntas legítimas (p. ej. «¿venden token para el parqueadero?»).",
            0,
            umbrales((None, "green"), (0.05, "orange"), (0.2, "red")),
        ),
        4,
        8,
    )
    lz.agregar(
        serie(
            "Revisiones fallidas por tipo",
            [
                (
                    f'sum by (revision) (rate(evaluador_revisiones_total{{{EVALUADOR},resultado="falla"}}[5m])) * 60',
                    "{{revision}}",
                )
            ],
            "none",
            "Respuestas por minuto que fallan cada revisión. Prueba con make degradar.",
        ),
        8,
        8,
    )
    lz.agregar(
        serie(
            "Bloqueos según el evaluador",
            [(f"sum by (veredicto) (rate(evaluador_bloqueos_total{{{EVALUADOR}}}[5m])) * 60", "{{veredicto}}")],
            "none",
            "Bloqueos por minuto: confirmados como ataque o probables falsos positivos.",
        ),
        8,
        8,
    )

    lz.fila("Trazas y logs")
    lz.agregar(
        {
            "type": "table",
            "title": "Últimas conversaciones (trazas)",
            "description": "Haz clic en un Trace ID para ver el árbol: agente → modelo → herramientas.",
            "datasource": TEMPO,
            "targets": [
                {
                    "refId": "A",
                    "datasource": TEMPO,
                    "queryType": "traceql",
                    "query": '{resource.service.name="agente-ferreteria" && name="invoke_agent asistente-ferreteria"}',
                    "limit": 20,
                    "tableType": "traces",
                }
            ],
        },
        12,
        10,
    )
    lz.agregar(
        {
            "type": "logs",
            "title": "Logs del agente",
            "description": "Cada log lleva trace_id: desde aquí se salta a la traza. "
            "Oculta los eventos que lee el evaluador (evento=respuesta).",
            "datasource": LOKI,
            "targets": [{"refId": "A", "datasource": LOKI, "expr": f'{{{SERVICIO}}} | evento!="respuesta"'}],
            "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True},
        },
        12,
        10,
    )
    return tablero(
        "torre-vision-general",
        "Torre de Control IA · Visión general",
        "Salud del agente: tráfico, errores, latencia, SLO, calidad, trazas y logs.",
        lz,
        ["slo"],
    )


def costos() -> dict:
    costo = f"agente_costo_usd_total{{{SERVICIO}}}"
    tokens = "gen_ai_client_token_usage"
    lz = Lienzo()
    lz.fila("Gasto")
    lz.agregar(
        stat(
            "Costo en el rango",
            f"sum(increase({costo}[$__range]))",
            "currencyUSD",
            "Dólares gastados en el rango elegido.",
            4,
        ),
        6,
        4,
    )
    lz.agregar(
        stat(
            "Costo por solicitud",
            f"sum(increase({costo}[$__range])) / "
            f'sum(increase(agente_solicitudes_total{{{SERVICIO},resultado="ok"}}[$__range]))',
            "currencyUSD",
            "Promedio por respuesta exitosa. Ojo: las preguntas que usan herramientas cuestan más.",
            5,
        ),
        6,
        4,
    )
    lz.agregar(
        stat(
            "Proyección mensual",
            f"sum(rate({costo}[1h])) * 3600 * 24 * 30",
            "currencyUSD",
            "Si el ritmo de la última hora siguiera 30 días. Así se detecta un gasto que se dispara.",
            2,
            umbrales((None, "green"), (50, "orange"), (200, "red")),
        ),
        6,
        4,
    )
    lz.agregar(
        stat(
            "Tokens en el rango",
            f"sum(increase({tokens}_sum{{{SERVICIO}}}[$__range]))",
            "short",
            "Tokens de entrada más salida.",
            0,
        ),
        6,
        4,
    )
    lz.fila("Tendencias")
    lz.agregar(
        serie(
            "Costo por hora (al ritmo actual)",
            [(f"sum by (gen_ai_response_model) (rate({costo}[5m])) * 3600", "{{gen_ai_response_model}}")],
            "currencyUSD",
            "USD por hora según los últimos 5 minutos, por modelo.",
        ),
        12,
        8,
    )
    lz.agregar(
        serie(
            "Tokens por minuto",
            [(f"sum by (gen_ai_token_type) (rate({tokens}_sum{{{SERVICIO}}}[1m])) * 60", "{{gen_ai_token_type}}")],
            "short",
            "input = lo que se envía al modelo (crece con cada paso); output = lo que genera.",
        ),
        12,
        8,
    )
    lz.agregar(
        serie(
            "Tokens de entrada por llamada al modelo",
            [
                (
                    f'sum(rate({tokens}_sum{{{SERVICIO},gen_ai_token_type="input"}}[5m])) / '
                    f'sum(rate({tokens}_count{{{SERVICIO},gen_ai_token_type="input"}}[5m]))',
                    "promedio",
                )
            ],
            "short",
            "Cada paso reenvía toda la conversación. Si esto sube, sube el costo: candidato a prompt caching.",
        ),
        12,
        8,
    )
    lz.agregar(
        {
            "type": "bargauge",
            "title": "Intentos de injection por origen y regla (rango)",
            "description": "usuario: mensajes bloqueados en /chat; cada uno es una llamada al modelo que no se "
            "pagó. herramienta: textos con instrucciones escondidas en datos de la tienda (injection "
            "indirecta), retirados antes de llegar al modelo.",
            "datasource": PROM,
            "targets": [
                {
                    "refId": "A",
                    "datasource": PROM,
                    "expr": "sum by (origen, regla) "
                    f"(increase(agente_injection_detectado_total{{{SERVICIO}}}[$__range]))",
                    "legendFormat": "{{origen}} · {{regla}}",
                    "instant": True,
                }
            ],
            "fieldConfig": {
                "defaults": {"unit": "none", "decimals": 0, "color": {"mode": "fixed", "fixedColor": "purple"}}
            },
            "options": {"orientation": "horizontal", "displayMode": "basic"},
        },
        12,
        8,
    )
    # Al final, para no mover los id de los paneles que enlazan las alertas.
    lz.fila("Tope diario (solo con un proveedor de pago)")
    hoy = f"max(agente_tope_gasto_hoy_usd{{{SERVICIO}}})"
    limite = f"max(agente_tope_limite_usd{{{SERVICIO}}})"
    lz.agregar(
        stat(
            "Gasto real de hoy",
            hoy,
            "currencyUSD",
            "Gasto del día en el proveedor de pago (hora de Colombia). Se reinicia a medianoche.",
            4,
        ),
        6,
        4,
    )
    lz.agregar(
        stat(
            "Tope usado",
            f"{hoy} / {limite}",
            "percentunit",
            "Gasto de hoy sobre TOPE_DIARIO_USD. Al llegar al 100 % el agente responde con el simulado.",
            0,
            umbrales((None, "green"), (0.8, "orange"), (1, "red")),
        ),
        6,
        4,
    )
    lz.agregar(
        serie(
            "Gasto de hoy frente al tope",
            [(hoy, "gasto de hoy"), (limite, "tope")],
            "currencyUSD",
            "Cuando la línea del gasto toca la del tope, se dispara la alerta y el agente cambia al simulado.",
        ),
        12,
        8,
    )
    lz.fila("Modo guardián (solo con un proveedor de pago)")
    nivel = f"agente_guardian_nivel{{{SERVICIO}}}"
    modelo_actual = stat(
        "Modelo que responde",
        f"max by (gen_ai_request_model) ({nivel})",
        "none",
        "Escalón de la escalera que atiende ahora (0 = el modelo principal). El nombre es el modelo.",
        0,
        umbrales((None, "green"), (1, "orange"), (2, "red")),
    )
    modelo_actual["targets"][0]["legendFormat"] = "{{gen_ai_request_model}}"
    modelo_actual["options"]["textMode"] = "value_and_name"
    lz.agregar(modelo_actual, 6, 8)
    lz.agregar(
        serie(
            "Escalón del guardián",
            [(f"max by (gen_ai_request_model) ({nivel})", "{{gen_ai_request_model}}")],
            "none",
            "Cada bajada es un cambio de modelo por presupuesto o por SLO; el motivo está en Loki "
            '({service_name="agente-ferreteria"} | evento="guardian_cambio").',
        ),
        18,
        8,
    )
    return tablero(
        "torre-costos",
        "Torre de Control IA · Costos (FinOps)",
        "Cuánto cuesta el agente, en qué se van los tokens y a dónde va el gasto.",
        lz,
        ["finops"],
    )


def main() -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    for nombre, tablero_ in (("vision-general.json", vision_general()), ("costos.json", costos())):
        (CARPETA / nombre).write_text(json.dumps(tablero_, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"escrito {CARPETA / nombre}")


if __name__ == "__main__":
    main()
