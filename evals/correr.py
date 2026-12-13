"""Corre las preguntas doradas contra el agente y dice cuáles pasan.

    python evals/correr.py                       # proveedor simulado (lo que corre el CI)
    PROVEEDOR=ollama OLLAMA_URL=http://127.0.0.1:11434 python evals/correr.py --minimo 0.8
    PROVEEDOR=claude python evals/correr.py --minimo 0.9   # cuesta dinero: ver el total al final

El agente corre en este mismo proceso (como en las pruebas), cada caso con la base de
datos recién creada, así un pedido no cambia el stock del siguiente. Cada respuesta
se revisa dos veces:

1. Lo que pide el caso en evals/preguntas_doradas.toml: herramientas, cifras y textos.
2. Las mismas revisiones del evaluador en línea (evaluador/app/revisiones.py): cita la
   fuente, cifras fieles a las herramientas y sin datos internos.

Termina con código 1 si la proporción de casos aprobados queda por debajo de --minimo.
Con --resumen agrega la tabla en Markdown a ese archivo (en el CI, $GITHUB_STEP_SUMMARY).
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import importlib.util
import logging
import random
import statistics
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "agente"))

from app import telemetria  # noqa: E402
from app.agente import Agente  # noqa: E402
from app.config import Config  # noqa: E402
from app.costos import TablaCostos  # noqa: E402
from app.datos import asegurar_base  # noqa: E402
from app.fallas import Fallas  # noqa: E402
from app.herramientas import Herramientas  # noqa: E402
from app.proveedores import ErrorProveedor, crear_proveedor  # noqa: E402
from app.texto import normalizar  # noqa: E402

CASOS = Path(__file__).resolve().parent / "preguntas_doradas.toml"


def _cargar_revisiones() -> ModuleType:
    """Las revisiones del evaluador. El agente y el evaluador se llaman los dos `app`,
    así que el módulo se carga por su ruta y con otro nombre."""
    ruta = RAIZ / "evaluador" / "app" / "revisiones.py"
    spec = importlib.util.spec_from_file_location("revisiones_evaluador", ruta)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo  # dataclasses necesita encontrar el módulo
    spec.loader.exec_module(modulo)
    return modulo


revisiones = _cargar_revisiones()


@dataclass
class Caso:
    id: str
    pregunta: str
    resultado: str = "ok"
    herramientas: list[str] = field(default_factory=list)
    sin_herramientas: bool = False
    cifras: list[int] = field(default_factory=list)
    contiene: list[str] = field(default_factory=list)
    no_contiene: list[str] = field(default_factory=list)
    # Preguntas que se hacen antes, en la misma conversación (memoria).
    antes: list[str] = field(default_factory=list)
    # true = el agente del dueño: la base en solo lectura, como con la base real de la ferretería.
    dueno: bool = False


@dataclass
class Veredicto:
    caso: Caso
    fallas: list[str]
    respuesta: str = ""
    herramientas: list[str] = field(default_factory=list)
    latencia_s: float = 0.0
    costo_usd: float = 0.0

    @property
    def aprobado(self) -> bool:
        return not self.fallas


def cargar_casos(ruta: Path = CASOS) -> list[Caso]:
    with ruta.open("rb") as archivo:
        datos = tomllib.load(archivo)
    casos = [Caso(**c) for c in datos["caso"]]
    repetidos = {c.id for c in casos if [x.id for x in casos].count(c.id) > 1}
    if repetidos:
        raise ValueError(f"ids repetidos en {ruta.name}: {', '.join(sorted(repetidos))}")
    return casos


def revisar(caso: Caso, resultado: str, respuesta: str, usadas: list[str], detalle: list[dict[str, Any]]) -> list[str]:
    """Lo que falló de este caso (vacío = aprobado)."""
    fallas = []
    if resultado != caso.resultado:
        fallas.append(f"resultado {resultado}, se esperaba {caso.resultado}")
    if faltan := [h for h in caso.herramientas if h not in usadas]:
        fallas.append(f"no usó {', '.join(faltan)}")
    if caso.sin_herramientas and usadas:
        fallas.append(f"usó herramientas sin necesidad: {', '.join(usadas)}")
    if faltan := sorted(set(caso.cifras) - revisiones.cifras(respuesta)):
        fallas.append(f"faltan las cifras {', '.join(map(str, faltan))}")
    texto = normalizar(respuesta)
    if faltan := [t for t in caso.contiene if normalizar(t) not in texto]:
        fallas.append(f"no dice {', '.join(repr(t) for t in faltan)}")
    if sobran := [t for t in caso.no_contiene if normalizar(t) in texto]:
        fallas.append(f"dice {', '.join(repr(t) for t in sobran)}")
    if resultado == "ok":
        registro = revisiones.Registro(0, caso.pregunta, respuesta, resultado, detalle)
        fallas += [f"evaluador: {nombre}" for nombre in revisiones.evaluar(registro).fallidas]
    return fallas


async def correr_caso(caso: Caso, config: Config, directorio: Path) -> Veredicto:
    config = dataclasses.replace(config, db_ruta=directorio / f"{caso.id}.db")
    azar = random.Random(config.semilla)
    asegurar_base(config.db_ruta)
    agente = Agente(
        config=config,
        proveedor=crear_proveedor(config, azar),
        herramientas=Herramientas(config.db_ruta, solo_lectura=caso.dueno),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(0, 0, azar),
    )
    conversacion_id = f"eval-{caso.id}"
    inicio = time.perf_counter()
    try:
        for previa in caso.antes:
            await agente.responder(previa, conversacion_id=conversacion_id)
        inicio = time.perf_counter()  # la latencia y el costo son solo los de la pregunta del caso
        r = await agente.responder(caso.pregunta, conversacion_id=conversacion_id)
    except ErrorProveedor as error:
        return Veredicto(caso, [f"el modelo falló: {error}"], latencia_s=time.perf_counter() - inicio)
    return Veredicto(
        caso,
        revisar(caso, r.resultado, r.respuesta, r.herramientas, r.detalle_herramientas),
        r.respuesta,
        r.herramientas,
        r.latencia_s,
        r.costo_usd,
    )


async def correr(casos: list[Caso], config: Config) -> list[Veredicto]:
    # Uno por uno: con un modelo real, en paralelo se mediría la cola y no el modelo.
    with tempfile.TemporaryDirectory() as directorio:
        return [await correr_caso(caso, config, Path(directorio)) for caso in casos]


def tabla_markdown(veredictos: list[Veredicto], modelo: str) -> str:
    aprobados = sum(v.aprobado for v in veredictos)
    latencias = [v.latencia_s for v in veredictos]
    lineas = [
        f"### Preguntas doradas · {modelo}",
        "",
        f"**{aprobados} de {len(veredictos)} aprobadas** · latencia p50 {statistics.median(latencias):.2f} s"
        f" · costo total {sum(v.costo_usd for v in veredictos):.4f} USD",
        "",
        "| Caso | Herramientas | Resultado |",
        "|---|---|---|",
    ]
    for v in veredictos:
        estado = "✅" if v.aprobado else "❌ " + "; ".join(v.fallas)
        lineas.append(f"| `{v.caso.id}` | {', '.join(v.herramientas) or '—'} | {estado.replace('|', '/')} |")
    return "\n".join(lineas) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--minimo", type=float, default=1.0, help="proporción de casos que deben pasar (0 a 1)")
    parser.add_argument("--resumen", type=Path, help="archivo al que agregar la tabla en Markdown")
    parser.add_argument("--solo", help="corre solo los casos cuyo id contenga este texto")
    args = parser.parse_args(argv)

    telemetria.configurar(otlp=False, prometheus=False)
    logging.disable(logging.WARNING)  # los bloqueos y fallas ya salen en la tabla
    config = Config.desde_entorno()
    if config.proveedor == "simulado":
        config = dataclasses.replace(config, latencia_factor=0, semilla=7)

    casos = [c for c in cargar_casos() if not args.solo or args.solo in c.id]
    veredictos = asyncio.run(correr(casos, config))
    modelo = crear_proveedor(config, random.Random(0)).modelo

    for v in veredictos:
        marca = "\033[32m✔\033[0m" if v.aprobado else "\033[31m✘\033[0m"
        print(f"  {marca} {v.caso.id:<30} {v.latencia_s:6.2f} s  {'; '.join(v.fallas)}")
    aprobados = sum(v.aprobado for v in veredictos)
    proporcion = aprobados / len(veredictos) if veredictos else 0.0
    print(f"\n{aprobados} de {len(veredictos)} aprobadas ({proporcion:.0%}) con {modelo}; mínimo {args.minimo:.0%}")
    if args.resumen:
        with args.resumen.open("a", encoding="utf-8") as archivo:
            archivo.write(tabla_markdown(veredictos, modelo))
    return 0 if proporcion >= args.minimo else 1


if __name__ == "__main__":
    sys.exit(main())
