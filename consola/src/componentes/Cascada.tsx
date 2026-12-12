import { useEffect, useState } from "react";
import { ErrorApi, leerTraza, type Traza } from "../api";
import { GRAFANA_URL } from "../config";
import { enlaceTraza, latencia } from "../formato";
import { Icono } from "./Icono";

type Estado =
  | { tipo: "esperando" } // Tempo aún no la tiene: se reintenta
  | { tipo: "ok"; traza: Traza }
  | { tipo: "error"; mensaje: string };

const REINTENTO_MS = 3_000;
const MAX_INTENTOS = 10; // unos 30 s: la telemetría se exporta cada 10 s

/**
 * Cascada de spans de una respuesta: dónde se fue el tiempo (modelo, herramientas…).
 * Úsala con key={traceId}: cada traza nueva monta un componente nuevo con su propio estado.
 */
export function Cascada({ traceId, reintentoMs = REINTENTO_MS }: { traceId?: string; reintentoMs?: number }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "esperando" });

  useEffect(() => {
    if (!traceId) return;
    let vigente = true;
    let intentos = 0;
    let temporizador: ReturnType<typeof setTimeout>;

    const pedir = async () => {
      intentos += 1;
      try {
        const traza = await leerTraza(traceId);
        if (!vigente) return;
        if (traza) setEstado({ tipo: "ok", traza });
        else if (intentos < MAX_INTENTOS) temporizador = setTimeout(pedir, reintentoMs);
        else setEstado({ tipo: "error", mensaje: "La traza no llegó a Tempo. Revisa que el stack de observabilidad esté arriba." });
      } catch (error) {
        if (vigente) setEstado({ tipo: "error", mensaje: error instanceof ErrorApi ? error.message : "No se pudo leer la traza." });
      }
    };
    void pedir();
    return () => {
      vigente = false;
      clearTimeout(temporizador);
    };
  }, [traceId, reintentoMs]);

  const grafana = traceId ? enlaceTraza(traceId, GRAFANA_URL) : null;

  return (
    <section id="cascada" className="panel cascada" aria-labelledby="titulo-cascada">
      <div className="panel-cabecera">
        <div>
          <h2 id="titulo-cascada">
            Cascada de la traza{estado.tipo === "ok" ? ` · ${latencia(estado.traza.duracion_ms / 1000)}` : ""}
          </h2>
          <p className="subtitulo">
            {traceId ? <span className="mono">trace_id {traceId.slice(0, 16)}…</span> : "Envía un mensaje para ver en qué se fue el tiempo de la respuesta."}
          </p>
        </div>
        {grafana && (
          <a className="boton-secundario" href={grafana} target="_blank" rel="noreferrer">
            Abrir en Grafana <Icono nombre="externo" tamano={14} />
          </a>
        )}
      </div>

      {traceId && (
        <div className="cascada-cuerpo" aria-live="polite">
          {estado.tipo === "esperando" && <p className="tenue">Esperando a que la traza llegue a Tempo (unos 10 s)…</p>}
          {estado.tipo === "error" && <p className="aviso-error">{estado.mensaje}</p>}
          {estado.tipo === "ok" && <Filas traza={estado.traza} />}
        </div>
      )}
    </section>
  );
}

function Filas({ traza }: { traza: Traza }) {
  const total = traza.duracion_ms || 1;
  return (
    <ol className="cascada-filas">
      {traza.spans.map((s, i) => (
        <li key={`${s.nombre}-${i}`} className={`cascada-fila tipo-${s.error ? "error" : s.tipo}`}>
          <span className={`cascada-nombre mono sangria-${Math.min(s.profundidad, 4)}`}>
            {s.nombre}
            {s.error && <span className="solo-lector"> (con error)</span>}
          </span>
          <svg className="cascada-pista" preserveAspectRatio="none" aria-hidden="true">
            <rect className="cascada-fondo" width="100%" height="100%" rx="4" />
            <rect
              className="cascada-barra"
              x={`${(s.inicio_ms / total) * 100}%`}
              width={`${Math.max((s.duracion_ms / total) * 100, 0.4)}%`}
              height="100%"
              rx="4"
            />
          </svg>
          <span className="cascada-duracion mono">{latencia(s.duracion_ms / 1000)}</span>
        </li>
      ))}
    </ol>
  );
}
