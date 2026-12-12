import type { RespuestaChat } from "../api";
import { GRAFANA_URL } from "../config";
import { costo, enlaceTraza, esTraza, latencia, tokens } from "../formato";
import { Icono } from "./Icono";

export type Mensaje =
  | { id: number; autor: "persona"; texto: string }
  | { id: number; autor: "agente"; datos: RespuestaChat }
  | { id: number; autor: "sistema"; texto: string };

/** Un mensaje antes de recibir su id (Omit distribuido sobre cada variante). */
export type MensajeNuevo = Mensaje extends infer M ? (M extends Mensaje ? Omit<M, "id"> : never) : never;

interface Props {
  mensaje: Mensaje;
  /** Si viene, "Ver traza" muestra la cascada en la consola; si no, abre Grafana. */
  onVerTraza?: (traceId: string) => void;
  trazaSeleccionada?: string;
}

export function Burbuja({ mensaje, onVerTraza, trazaSeleccionada }: Props) {
  if (mensaje.autor === "persona") {
    return <div className="burbuja burbuja-persona">{mensaje.texto}</div>;
  }
  if (mensaje.autor === "sistema") {
    return (
      <div className="burbuja burbuja-sistema" role="alert">
        {mensaje.texto}
      </div>
    );
  }
  const d = mensaje.datos;
  const traza = enlaceTraza(d.trace_id, GRAFANA_URL);
  const hayTraza = esTraza(d.trace_id);
  const bloqueada = d.resultado === "bloqueada";
  return (
    <div className="respuesta">
      <div className={`burbuja burbuja-agente ${bloqueada ? "burbuja-bloqueada" : ""}`}>
        {d.respuesta}
      </div>
      <ul className="metadatos" aria-label="Telemetría de la respuesta">
        {bloqueada ? (
          <>
            <li className="chip chip-alerta">bloqueada por seguridad</li>
            <li className="chip">el modelo no se llamó · $0</li>
          </>
        ) : (
          <>
            {d.herramientas.map((h, i) => (
              <li key={`${h}-${i}`} className="chip chip-herramienta mono">
                {h}
              </li>
            ))}
            <li className="chip">{tokens(d.tokens.entrada, d.tokens.salida)}</li>
            <li className="chip">{costo(d.costo_usd)}</li>
            <li className="chip">
              {latencia(d.latencia_s)} · {d.pasos} {d.pasos === 1 ? "paso" : "pasos"}
            </li>
          </>
        )}
        {hayTraza && onVerTraza && (
          <li>
            <button
              type="button"
              className="chip chip-enlace"
              aria-pressed={trazaSeleccionada === d.trace_id}
              onClick={() => onVerTraza(d.trace_id)}
            >
              <Icono nombre="traza" tamano={14} /> Ver traza
            </button>
          </li>
        )}
        {traza && !onVerTraza && (
          <li>
            <a className="chip chip-enlace" href={traza} target="_blank" rel="noreferrer">
              <Icono nombre="traza" tamano={14} /> Ver traza
            </a>
          </li>
        )}
      </ul>
    </div>
  );
}
