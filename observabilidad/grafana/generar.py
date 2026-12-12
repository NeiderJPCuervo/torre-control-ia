"""Genera los dashboards de Grafana como código.

Edita este archivo (no el JSON) y vuelve a generar:

    python observabilidad/grafana/generar.py

Grafana recarga los JSON de dashboards/ al reiniciar el contenedor de
observabilidad (o en unos segundos si cambia el archivo).

Por qué ventanas de 1m: los datos llegan cada 10 s, y así los paneles reaccionan
rápido cuando inyectas fallas. Los indicadores de SLO usan todo el rango elegido.

Diseño (igual en los tres tableros y en la consola web):
- Cada color significa siempre lo mismo: verde = bien, ámbar = cuidado, rojo = mal,
  violeta = seguridad, azul = información. Son los colores de consola/src/estilos.css.
- Los indicadores muestran el número en color y una minigráfica, sin fondos saturados.
- Ningún panel dice "No data": cada uno explica por qué está vacío.
- Las alertas enlazan paneles por su id (alertas/reglas.yaml). Esos paneles llevan un
  id fijo y main() comprueba que cada enlace apunte a un panel que existe.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CARPETA = Path(__file__).parent / "dashboards"
REGLAS = Path(__file__).parent / "alertas" / "reglas.yaml"
PROM = {"type": "prometheus", "uid": "prometheus"}
TEMPO = {"type": "tempo", "uid": "tempo"}
LOKI = {"type": "loki", "uid": "loki"}
SERVICIO = 'service_name="agente-ferreteria"'
# Métricas del agente que llevan proveedor y modelo: se filtran con las variables del tablero.
FILTRO = f'{SERVICIO},gen_ai_provider_name=~"$proveedor",gen_ai_request_model=~"$modelo"'
EVALUADOR = 'service_name="evaluador"'
CONSOLA_URL = "http://127.0.0.1:8030"

# Paleta semántica (la misma de la consola web).
BIEN = "#6ee7b7"
CUIDADO = "#fbbf24"
MAL = "#f87171"
SEGURIDAD = "#c4b5fd"
INFO = "#60a5fa"
ACENTO = "#5eead4"
NEUTRO = "#64748b"
TENUE = "#9aa7b4"

# Consultas reutilizadas (PromQL).
TOTAL_1M = f"sum(rate(agente_solicitudes_total{{{FILTRO}}}[1m]))"
ERRORES_1M = f'(sum(rate(agente_solicitudes_total{{{FILTRO},resultado="error"}}[1m])) or vector(0))'


def p(n: float, metrica: str, por: str = "le", ventana: str = "1m", filtro: str = FILTRO) -> str:
    return f"histogram_quantile({n}, sum by ({por}) (rate({metrica}_bucket{{{filtro}}}[{ventana}])))"


def burn(ventana: str) -> str:
    """Burn rate del SLO de disponibilidad (99 %): igual que las alertas de reglas.yaml."""
    return (
        f'(sum(rate(agente_solicitudes_total{{{SERVICIO},resultado="error"}}[{ventana}])) or vector(0))'
        f" / sum(rate(agente_solicitudes_total{{{SERVICIO}}}[{ventana}])) / 0.01"
    )


class Lienzo:
    """Acomoda paneles en la grilla de 24 columnas de Grafana.

    `reservados` son los id que enlazan las alertas: solo los usa quien los pide.
    """

    def __init__(self, reservados: tuple[int, ...] = ()) -> None:
        self.paneles: list[dict] = []
        self.x = self.y = self.alto_fila = 0
        self.reservados = set(reservados)
        self.siguiente = 1

    def _id_libre(self) -> int:
        usados = {panel["id"] for panel in self.paneles}
        while self.siguiente in self.reservados or self.siguiente in usados:
            self.siguiente += 1
        return self.siguiente

    def agregar(self, panel: dict, ancho: int, alto: int, id_fijo: int | None = None) -> None:
        if id_fijo is not None and id_fijo not in self.reservados:
            raise ValueError(f"El id {id_fijo} no está entre los reservados")
        if self.x + ancho > 24:
            self.x, self.y, self.alto_fila = 0, self.y + self.alto_fila, 0
        panel["id"] = id_fijo if id_fijo is not None else self._id_libre()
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


def color_por_nombre(colores: dict[str, str]) -> list[dict]:
    return [
        {
            "matcher": {"id": "byName", "options": nombre},
            "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}],
        }
        for nombre, color in colores.items()
    ]


def stat(
    titulo: str,
    expr: str,
    unidad: str,
    descripcion: str,
    decimales: int = 2,
    colores: dict | None = None,
    sin_datos: str = "Sin tráfico aún",
    rango: bool = False,
) -> dict:
    """Indicador: número en color y minigráfica.

    Con rango=True la consulta usa $__range (todo el periodo elegido) y se evalúa una
    vez: no hay minigráfica, porque cada punto mediría lo mismo que el número.
    """
    colores = colores or umbrales((None, INFO))
    # Grafana pinta el texto de "sin datos" con el color base. Un escalón gris debajo de
    # todo evita que "Sin evaluar aún" salga en rojo como si fuera una falla.
    pasos = colores["steps"]
    colores = {**colores, "steps": [{"value": None, "color": NEUTRO}, {**pasos[0], "value": -1e12}, *pasos[1:]]}
    return {
        "type": "stat",
        "title": titulo,
        "description": descripcion,
        "datasource": PROM,
        "targets": [{"refId": "A", "datasource": PROM, "expr": expr, "instant": rango, "range": not rango}],
        "fieldConfig": {
            "defaults": {
                "unit": unidad,
                "decimals": decimales,
                "noValue": sin_datos,
                "thresholds": colores,
                "color": {"mode": "thresholds"},
            },
            "overrides": [],
        },
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "value",
            "graphMode": "none" if rango else "area",
            "textMode": "value",
            "justifyMode": "center",
            "wideLayout": True,
        },
    }


def medidor(
    titulo: str, expr: str, descripcion: str, objetivo: float, minimo: float, sin_datos: str = "Sin tráfico aún"
) -> dict:
    """Medidor de un SLO: rojo bajo el objetivo, verde desde el objetivo."""
    panel = stat(titulo, expr, "percentunit", descripcion, 1, sin_datos=sin_datos, rango=True)
    panel["type"] = "gauge"
    panel["fieldConfig"]["defaults"].update(
        {"min": minimo, "max": 1, "thresholds": umbrales((None, MAL), (objetivo, BIEN))}
    )
    panel["options"] = {
        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "showThresholdMarkers": True,
        "showThresholdLabels": False,
    }
    return panel


def serie(
    titulo: str,
    consultas: list[tuple[str, str]],
    unidad: str,
    descripcion: str,
    limite: float | None = None,
    colores: dict[str, str] | None = None,
    sin_datos: str = "Sin tráfico aún",
    apilar: bool = False,
    leyenda_tabla: bool = False,
    tono: str = INFO,
) -> dict:
    """Serie de tiempo. Las series sin color propio van en tonos de `tono`: así una
    serie cualquiera nunca sale verde o roja por azar y se confunde con bien o mal."""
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
            "defaults": {
                "unit": unidad,
                "noValue": sin_datos,
                "color": {"mode": "shades", "fixedColor": tono},
                "custom": {
                    "drawStyle": "line",
                    "lineInterpolation": "smooth",
                    "lineWidth": 2,
                    "fillOpacity": 18,
                    "gradientMode": "opacity",
                    "showPoints": "never",
                    "axisSoftMin": 0,
                    "axisBorderShow": False,
                    "stacking": {"mode": "normal" if apilar else "none", "group": "A"},
                },
            },
            "overrides": color_por_nombre(colores or {}),
        },
        "options": {
            "legend": {
                "displayMode": "table" if leyenda_tabla else "list",
                "placement": "bottom",
                "calcs": ["mean", "max"] if leyenda_tabla else [],
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    }
    if limite is not None:
        panel["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"] = {"mode": "dashed"}
        panel["fieldConfig"]["defaults"]["thresholds"] = umbrales((None, "transparent"), (limite, MAL))
    if len(consultas) == 1 and "{{" not in consultas[0][1]:
        panel["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": tono}
    return panel


def barras(titulo: str, expr: str, leyenda: str, descripcion: str, color: str, sin_datos: str) -> dict:
    """Barras horizontales sobre todo el rango elegido (por ejemplo, un top 5)."""
    return {
        "type": "bargauge",
        "title": titulo,
        "description": descripcion,
        "datasource": PROM,
        "targets": [{"refId": "A", "datasource": PROM, "expr": expr, "legendFormat": leyenda, "instant": True}],
        "fieldConfig": {
            "defaults": {
                "unit": "none",
                "decimals": 0,
                "min": 0,
                "noValue": sin_datos,
                "color": {"mode": "fixed", "fixedColor": color},
            },
            "overrides": [],
        },
        "options": {
            "orientation": "horizontal",
            "displayMode": "gradient",
            "showUnfilled": True,
            "valueMode": "color",
            "namePlacement": "top",
            "sizing": "auto",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        },
    }


def logs(titulo: str, expr: str, descripcion: str) -> dict:
    return {
        "type": "logs",
        "title": titulo,
        "description": descripcion,
        "datasource": LOKI,
        "targets": [{"refId": "A", "datasource": LOKI, "expr": expr}],
        "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True},
    }


VARIABLES = [
    {
        "name": "proveedor",
        "label": "Proveedor",
        "type": "query",
        "datasource": PROM,
        "query": {
            "query": f"label_values(agente_solicitudes_total{{{SERVICIO}}}, gen_ai_provider_name)",
            "refId": "proveedor",
        },
        "refresh": 2,
        "includeAll": True,
        "multi": True,
        "allValue": ".*",
        "current": {"text": ["All"], "value": ["$__all"]},
        "sort": 1,
    },
    {
        "name": "modelo",
        "label": "Modelo",
        "type": "query",
        "datasource": PROM,
        "query": {
            "query": "label_values(agente_solicitudes_total"
            f'{{{SERVICIO},gen_ai_provider_name=~"$proveedor"}}, gen_ai_request_model)',
            "refId": "modelo",
        },
        "refresh": 2,
        "includeAll": True,
        "multi": True,
        "allValue": ".*",
        "current": {"text": ["All"], "value": ["$__all"]},
        "sort": 1,
    },
]


def anotacion_loki(nombre: str, expr: str, color: str) -> dict:
    return {
        "name": nombre,
        "datasource": LOKI,
        "enable": True,
        "iconColor": color,
        # Sin expr en este nivel, Grafana 13 no lanza la consulta (target solo no basta).
        "expr": expr,
        "target": {"refId": "Anno", "expr": expr, "queryType": "range"},
    }


ANOTACIONES = [
    {
        # Las alertas de Grafana marcan los paneles que enlazan (inicio y fin).
        "builtIn": 1,
        "name": "Alertas y anotaciones",
        "datasource": {"type": "grafana", "uid": "-- Grafana --"},
        "enable": True,
        "hide": True,
        "iconColor": "rgba(0, 211, 255, 1)",
        "type": "dashboard",
    },
    # make caos, lento, degradar y calma reinician el agente: cada arranque es un paso del game day.
    anotacion_loki("Game day (arranques del agente)", f'{{{SERVICIO}}} | evento="arranque"', ACENTO),
    anotacion_loki(
        "Guardián (cambios de modelo y tope)", f'{{{SERVICIO}}} | evento=~"guardian_cambio|tope_superado"', CUIDADO
    ),
]


def tablero(uid: str, titulo: str, descripcion: str, lienzo: Lienzo, etiquetas: list[str], variables=True) -> dict:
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
        "annotations": {"list": ANOTACIONES},
        "templating": {"list": VARIABLES if variables else []},
        "links": [
            {"title": "Visión general", "type": "link", "url": "/d/torre-vision-general", "keepTime": True},
            {"title": "Guardián y SLO", "type": "link", "url": "/d/torre-slo", "keepTime": True},
            {"title": "Costos (FinOps)", "type": "link", "url": "/d/torre-costos", "keepTime": True},
            {"title": "Consola web", "type": "link", "url": CONSOLA_URL, "targetBlank": True, "icon": "external link"},
        ],
        "panels": lienzo.paneles,
    }


def vision_general() -> dict:
    # Ids que enlazan las alertas: 2 telemetría, 3 tasa de error, 4 latencia p95, 14 calidad.
    lz = Lienzo(reservados=(2, 3, 4, 14))
    lz.fila("Señales doradas y SLO")
    lz.agregar(stat("Solicitudes/min", f"{TOTAL_1M} * 60", "none", "Ritmo actual de solicitudes de chat.", 1), 4, 4, 2)
    lz.agregar(
        stat(
            "Tasa de error",
            f"{ERRORES_1M} / {TOTAL_1M}",
            "percentunit",
            "Solicitudes que terminaron en error (503) en el último minuto. Alerta: > 5 %.",
            colores=umbrales((None, BIEN), (0.01, CUIDADO), (0.05, MAL)),
        ),
        4,
        4,
        3,
    )
    lz.agregar(
        stat(
            "Latencia p95",
            p(0.95, "agente_solicitud_duracion_seconds"),
            "s",
            "El 95 % de las solicitudes tarda menos que esto. Objetivo: < 3 s.",
            colores=umbrales((None, BIEN), (2.5, CUIDADO), (3, MAL)),
        ),
        4,
        4,
        4,
    )
    lz.agregar(
        stat(
            "Disponibilidad",
            f'1 - ((sum(increase(agente_solicitudes_total{{{FILTRO},resultado="error"}}[$__range])) or vector(0))'
            f" / sum(increase(agente_solicitudes_total{{{FILTRO}}}[$__range])))",
            "percentunit",
            "SLO de disponibilidad: solicitudes sin error en el rango elegido. Objetivo: ≥ 99 %.",
            colores=umbrales((None, MAL), (0.99, BIEN)),
            rango=True,
        ),
        4,
        4,
    )
    lz.agregar(
        stat(
            "Bajo 3 s",
            f'sum(increase(agente_solicitud_duracion_seconds_bucket{{{FILTRO},le="3"}}[$__range]))'
            f" / sum(increase(agente_solicitud_duracion_seconds_count{{{FILTRO}}}[$__range]))",
            "percentunit",
            "SLO de latencia: solicitudes que tardaron menos de 3 s en el rango elegido. Objetivo: ≥ 95 %.",
            colores=umbrales((None, MAL), (0.95, BIEN)),
            rango=True,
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
            umbrales((None, SEGURIDAD)),
            rango=True,
        ),
        4,
        4,
    )

    lz.fila("Tráfico, errores y latencia")
    lz.agregar(
        serie(
            "Solicitudes por resultado",
            [(f"sum by (resultado) (rate(agente_solicitudes_total{{{FILTRO}}}[1m])) * 60", "{{resultado}}")],
            "none",
            "Solicitudes por minuto, apiladas: ok, bloqueada (injection) o error.",
            colores={"ok": BIEN, "bloqueada": SEGURIDAD, "error": MAL},
            apilar=True,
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
            colores={"p50": ACENTO, "p95": INFO, "p99": TENUE},
            leyenda_tabla=True,
        ),
        12,
        8,
    )
    lz.agregar(
        barras(
            "Herramientas más usadas (top 5)",
            f"topk(5, sum by (gen_ai_tool_name) (increase(agente_herramienta_llamadas_total{{{SERVICIO}}}[$__range])))",
            "{{gen_ai_tool_name}}",
            "Llamadas a cada herramienta en el rango elegido.",
            INFO,
            "Ninguna herramienta llamada aún",
        ),
        8,
        8,
    )
    lz.agregar(
        serie(
            "Fallas de herramientas",
            [
                (
                    "sum by (gen_ai_tool_name, estado) "
                    f'(rate(agente_herramienta_llamadas_total{{{SERVICIO},estado!="ok"}}[1m])) * 60',
                    "{{gen_ai_tool_name}} · {{estado}}",
                )
            ],
            "none",
            "Por minuto. 'error' es una falla técnica (prueba make caos); 'error_negocio' es, por ejemplo, "
            "falta de stock.",
            sin_datos="Sin fallas de herramientas",
            tono=MAL,
        ),
        8,
        8,
    )
    modelo = serie(
        "Modelo: latencia por llamada y pasos",
        [
            (p(0.95, "gen_ai_client_operation_duration_seconds"), "p95 por llamada al modelo"),
            (
                f"sum(rate(agente_pasos_sum{{{FILTRO}}}[5m])) / sum(rate(agente_pasos_count{{{FILTRO}}}[5m]))",
                "pasos por solicitud",
            ),
        ],
        "s",
        "Cuánto tarda cada llamada al modelo (eje izquierdo) y cuántas llamadas necesita una respuesta (eje derecho).",
        colores={"p95 por llamada al modelo": INFO, "pasos por solicitud": NEUTRO},
    )
    modelo["fieldConfig"]["overrides"].append(
        {
            "matcher": {"id": "byName", "options": "pasos por solicitud"},
            "properties": [
                {"id": "unit", "value": "short"},
                {"id": "decimals", "value": 1},
                {"id": "custom.axisPlacement", "value": "right"},
                {"id": "custom.axisLabel", "value": "pasos"},
                {"id": "custom.fillOpacity", "value": 0},
                {"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}},
            ],
        }
    )
    lz.agregar(modelo, 8, 8)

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
            umbrales((None, MAL), (0.9, BIEN)),
            sin_datos="Sin evaluar aún",
            rango=True,
        ),
        4,
        8,
        14,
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
            umbrales((None, BIEN), (0.05, CUIDADO), (0.2, MAL)),
            sin_datos="Sin bloqueos",
            rango=True,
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
            sin_datos="Todas las respuestas pasan",
            tono=CUIDADO,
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
            colores={"confirmado": SEGURIDAD, "probable_falso_positivo": CUIDADO},
            sin_datos="Sin bloqueos",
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
            "fieldConfig": {"defaults": {"noValue": "Sin conversaciones aún"}, "overrides": []},
        },
        12,
        10,
    )
    lz.agregar(
        logs(
            "Logs del agente",
            f'{{{SERVICIO}}} | evento!="respuesta"',
            "Cada log lleva trace_id: desde aquí se salta a la traza. "
            "Oculta los eventos que lee el evaluador (evento=respuesta).",
        ),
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
    costo = f"agente_costo_usd_total{{{FILTRO}}}"
    tokens = "gen_ai_client_token_usage"
    # Ids que enlazan las alertas: 4 proyección mensual, 12 gasto real de hoy.
    lz = Lienzo(reservados=(4, 12))
    lz.fila("Gasto")
    lz.agregar(
        stat(
            "Costo en el rango",
            f"sum(increase({costo}[$__range]))",
            "currencyUSD",
            "Dólares gastados en el rango elegido.",
            4,
            rango=True,
        ),
        6,
        4,
    )
    lz.agregar(
        stat(
            "Costo por solicitud",
            f"sum(increase({costo}[$__range])) / "
            f'sum(increase(agente_solicitudes_total{{{FILTRO},resultado="ok"}}[$__range]))',
            "currencyUSD",
            "Promedio por respuesta exitosa. Ojo: las preguntas que usan herramientas cuestan más.",
            5,
            rango=True,
        ),
        6,
        4,
    )
    lz.agregar(
        stat(
            "Proyección mensual",
            f"sum(rate({costo}[1h])) * 3600 * 24 * 30",
            "currencyUSD",
            "Si el ritmo de la última hora siguiera 30 días. Así se detecta un gasto que se dispara. Alerta: > 50 USD.",
            2,
            umbrales((None, BIEN), (50, CUIDADO), (200, MAL)),
        ),
        6,
        4,
        4,
    )
    lz.agregar(
        stat(
            "Tokens en el rango",
            f"sum(increase({tokens}_sum{{{FILTRO}}}[$__range]))",
            "short",
            "Tokens de entrada más salida.",
            0,
            rango=True,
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
            [(f"sum by (gen_ai_token_type) (rate({tokens}_sum{{{FILTRO}}}[1m])) * 60", "{{gen_ai_token_type}}")],
            "short",
            "input = lo que se envía al modelo (crece con cada paso); output = lo que genera.",
            colores={"input": INFO, "output": ACENTO},
        ),
        12,
        8,
    )
    lz.agregar(
        serie(
            "Tokens de entrada por llamada al modelo",
            [
                (
                    f'sum(rate({tokens}_sum{{{FILTRO},gen_ai_token_type="input"}}[5m])) / '
                    f'sum(rate({tokens}_count{{{FILTRO},gen_ai_token_type="input"}}[5m]))',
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
        barras(
            "Intentos de injection por origen y regla (rango)",
            f"sum by (origen, regla) (increase(agente_injection_detectado_total{{{SERVICIO}}}[$__range]))",
            "{{origen}} · {{regla}}",
            "usuario: mensajes bloqueados en /chat; cada uno es una llamada al modelo que no se "
            "pagó. herramienta: textos con instrucciones escondidas en datos de la tienda (injection "
            "indirecta), retirados antes de llegar al modelo. Prueba con make ataque.",
            SEGURIDAD,
            "Sin intentos de injection",
        ),
        12,
        8,
    )
    lz.fila("Tope diario (solo con un proveedor de pago)")
    hoy = f"max(agente_tope_gasto_hoy_usd{{{SERVICIO}}})"
    limite = f"max(agente_tope_limite_usd{{{SERVICIO}}})"
    sin_tope = "Solo con un proveedor de pago"
    lz.agregar(
        stat(
            "Gasto real de hoy",
            hoy,
            "currencyUSD",
            "Gasto del día en el proveedor de pago (hora de Colombia). Se reinicia a medianoche.",
            4,
            sin_datos=sin_tope,
        ),
        6,
        8,
        12,
    )
    lz.agregar(
        stat(
            "Tope usado",
            f"{hoy} / {limite}",
            "percentunit",
            "Gasto de hoy sobre TOPE_DIARIO_USD. Al llegar al 100 % el agente responde con el simulado.",
            0,
            umbrales((None, BIEN), (0.8, CUIDADO), (1, MAL)),
            sin_datos=sin_tope,
        ),
        6,
        8,
    )
    lz.agregar(
        serie(
            "Gasto de hoy frente al tope",
            [(hoy, "gasto de hoy"), (limite, "tope")],
            "currencyUSD",
            "Cuando la línea del gasto toca la del tope, se dispara la alerta y el agente cambia al simulado.",
            colores={"gasto de hoy": INFO, "tope": MAL},
            sin_datos=sin_tope,
        ),
        12,
        8,
    )
    return tablero(
        "torre-costos",
        "Torre de Control IA · Costos (FinOps)",
        "Cuánto cuesta el agente, en qué se van los tokens y a dónde va el gasto.",
        lz,
        ["finops"],
    )


def guardian_slo() -> dict:
    """Fiabilidad: error budget, burn rate (las mismas cuentas que las alertas) y el guardián."""
    # Ids que enlazan las alertas: 6 burn rate, 11 escalón del guardián.
    lz = Lienzo(reservados=(6, 11))
    lz.fila("Objetivos de nivel de servicio (rango elegido)")
    lz.agregar(
        medidor(
            "Disponibilidad",
            f'1 - ((sum(increase(agente_solicitudes_total{{{SERVICIO},resultado="error"}}[$__range])) or vector(0))'
            f" / sum(increase(agente_solicitudes_total{{{SERVICIO}}}[$__range])))",
            "Solicitudes sin error. Objetivo: ≥ 99 %.",
            0.99,
            0.95,
        ),
        5,
        7,
    )
    lz.agregar(
        medidor(
            "Latencia bajo 3 s",
            f'sum(increase(agente_solicitud_duracion_seconds_bucket{{{SERVICIO},le="3"}}[$__range]))'
            f" / sum(increase(agente_solicitud_duracion_seconds_count{{{SERVICIO}}}[$__range]))",
            "Solicitudes que tardaron menos de 3 s. Objetivo: ≥ 95 %.",
            0.95,
            0.8,
        ),
        5,
        7,
    )
    lz.agregar(
        medidor(
            "Calidad",
            f'sum(increase(evaluador_respuestas_total{{{EVALUADOR},veredicto="aprobada"}}[$__range]))'
            f" / sum(increase(evaluador_respuestas_total{{{EVALUADOR}}}[$__range]))",
            "Respuestas aprobadas por el evaluador. Objetivo: ≥ 90 %.",
            0.9,
            0.7,
            "Sin evaluar aún",
        ),
        5,
        7,
    )
    presupuesto = stat(
        "Error budget restante",
        f'1 - ((sum(increase(agente_solicitudes_total{{{SERVICIO},resultado="error"}}[$__range])) or vector(0))'
        f" / sum(increase(agente_solicitudes_total{{{SERVICIO}}}[$__range]))) / 0.01",
        "percentunit",
        "Del 1 % de errores que permite el SLO de disponibilidad, cuánto queda en el rango elegido. "
        "Bajo 0 % el SLO ya no se cumple.",
        0,
        umbrales((None, MAL), (0, CUIDADO), (0.5, BIEN)),
        rango=True,
    )
    lz.agregar(presupuesto, 9, 7)

    lz.fila("Burn rate: qué tan rápido se gasta el error budget")
    burn_panel = serie(
        "Burn rate",
        [(burn("1h"), "1 h"), (burn("6h"), "6 h"), (burn("5m"), "5 min")],
        "none",
        "1 = se gasta justo el budget del mes. Las líneas punteadas son los umbrales de las alertas: "
        "6 (lenta: el budget dura 5 días) y 14,4 (rápida: dura 2 días).",
        colores={"1 h": INFO, "6 h": ACENTO, "5 min": TENUE},
    )
    defaults = burn_panel["fieldConfig"]["defaults"]
    defaults["decimals"] = 1
    # Que siempre se vean los dos umbrales, aunque el burn rate esté en 0.
    defaults["custom"]["axisSoftMax"] = 16
    defaults["custom"]["thresholdsStyle"] = {"mode": "dashed"}
    defaults["thresholds"] = umbrales((None, "transparent"), (6, CUIDADO), (14.4, MAL))
    burn_panel["fieldConfig"]["overrides"].append(
        {
            "matcher": {"id": "byName", "options": "5 min"},
            "properties": [{"id": "custom.fillOpacity", "value": 0}, {"id": "custom.lineWidth", "value": 1}],
        }
    )
    burn_panel["fieldConfig"]["overrides"].append(
        {
            "matcher": {"id": "byName", "options": "6 h"},
            "properties": [{"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 6]}}],
        }
    )
    lz.agregar(burn_panel, 16, 8, 6)
    lz.agregar(
        stat(
            "Burn rate 1 h",
            burn("1h"),
            "none",
            "Alerta rápida si supera 14,4 en 1 h y en 5 min a la vez.",
            1,
            umbrales((None, BIEN), (6, CUIDADO), (14.4, MAL)),
        ),
        4,
        8,
    )
    lz.agregar(
        stat(
            "Burn rate 6 h",
            burn("6h"),
            "none",
            "Alerta lenta si supera 6 en 6 h y en 30 min a la vez.",
            1,
            umbrales((None, BIEN), (6, CUIDADO), (14.4, MAL)),
        ),
        4,
        8,
    )

    lz.fila("Modo guardián (solo con un proveedor de pago)")
    nivel = f"agente_guardian_nivel{{{SERVICIO}}}"
    sin_guardian = "Inactivo: solo vigila modelos de pago"
    modelo_actual = stat(
        "Modelo que responde",
        f"max by (gen_ai_request_model) ({nivel})",
        "none",
        "Escalón de la escalera que atiende ahora (0 = el modelo principal). El nombre es el modelo.",
        0,
        umbrales((None, BIEN), (1, CUIDADO), (2, MAL)),
        sin_datos=sin_guardian,
    )
    modelo_actual["targets"][0]["legendFormat"] = "{{gen_ai_request_model}}"
    modelo_actual["options"]["textMode"] = "value_and_name"
    lz.agregar(modelo_actual, 6, 8)
    lz.agregar(
        serie(
            "Escalón del guardián",
            [(f"max by (gen_ai_request_model) ({nivel})", "{{gen_ai_request_model}}")],
            "none",
            "Cada subida es un cambio al siguiente escalón de la escalera, por presupuesto o por SLO. "
            "El motivo está en el panel de la derecha y en las anotaciones.",
            sin_datos=sin_guardian,
        ),
        9,
        8,
        11,
    )
    lz.agregar(
        logs(
            "Arranques y cambios de modelo",
            f'{{{SERVICIO}}} | evento=~"arranque|guardian_cambio|tope_superado"',
            "Con qué modelo y fallas arrancó el agente, cada cambio de escalón del guardián y los avisos "
            "de tope superado, con su motivo.",
        ),
        9,
        8,
    )
    return tablero(
        "torre-slo",
        "Torre de Control IA · Guardián y SLO",
        "Fiabilidad: objetivos, error budget, burn rate y el guardián que cambia de modelo para protegerlos.",
        lz,
        ["slo", "guardian"],
        variables=False,
    )


def comprobar_enlaces(tableros: dict[str, dict]) -> None:
    """Falla si una alerta de reglas.yaml enlaza un panel que no existe o es una fila."""
    texto = REGLAS.read_text(encoding="utf-8")
    enlaces = re.findall(r'__dashboardUid__: (\S+)\s+(?:#[^\n]*\n\s+)*__panelId__: "(\d+)"', texto)
    if len(enlaces) != texto.count("__dashboardUid__"):
        raise SystemExit("reglas.yaml: no se pudieron leer todos los enlaces a paneles")
    for uid, panel_id in enlaces:
        paneles = {p["id"]: p for p in tableros[uid]["panels"]} if uid in tableros else {}
        panel = paneles.get(int(panel_id))
        if panel is None or panel["type"] == "row":
            raise SystemExit(f"reglas.yaml enlaza el panel {panel_id} de {uid}, que no existe")


def main() -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    tableros = {
        "vision-general.json": vision_general(),
        "guardian-slo.json": guardian_slo(),
        "costos.json": costos(),
    }
    comprobar_enlaces({t["uid"]: t for t in tableros.values()})
    for nombre, tablero_ in tableros.items():
        (CARPETA / nombre).write_text(json.dumps(tablero_, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"escrito {CARPETA / nombre}")


if __name__ == "__main__":
    main()
