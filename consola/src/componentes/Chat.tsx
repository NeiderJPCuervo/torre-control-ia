import { useEffect, useRef, useState, type FormEvent } from "react";
import { enviarMensaje, ErrorApi } from "../api";
import { SUGERENCIAS } from "../sugerencias";
import { Icono } from "./Icono";
import { Burbuja, type Mensaje, type MensajeNuevo } from "./Mensaje";


interface Props {
  llave: string;
  /** Se llama con cada respuesta nueva y al pulsar "Ver traza". */
  onTraza?: (traceId: string) => void;
  trazaSeleccionada?: string;
}

export function Chat({ llave, onTraza, trazaSeleccionada }: Props) {
  const [mensajes, setMensajes] = useState<Mensaje[]>([]);
  const [texto, setTexto] = useState("");
  const [esperando, setEsperando] = useState(false);
  const [conversacionId, setConversacionId] = useState<string>();
  const siguienteId = useRef(0);
  const final = useRef<HTMLDivElement>(null);

  useEffect(() => {
    final.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [mensajes, esperando]);

  const agregar = (m: MensajeNuevo) =>
    setMensajes((previos) => [...previos, { ...m, id: siguienteId.current++ } as Mensaje]);

  async function enviar(contenido: string) {
    const limpio = contenido.trim();
    if (!limpio || esperando) return;
    agregar({ autor: "persona", texto: limpio });
    setTexto("");
    setEsperando(true);
    try {
      const datos = await enviarMensaje(limpio, { conversacionId, llave });
      setConversacionId(datos.conversacion_id);
      agregar({ autor: "agente", datos });
      onTraza?.(datos.trace_id);
    } catch (error) {
      const texto = error instanceof ErrorApi ? error.message : "Algo salió mal. Revisa la consola del navegador.";
      agregar({ autor: "sistema", texto });
    } finally {
      setEsperando(false);
    }
  }

  const alEnviar = (e: FormEvent) => {
    e.preventDefault();
    void enviar(texto);
  };

  const nueva = () => {
    setMensajes([]);
    setConversacionId(undefined);
  };

  return (
    <section className="panel chat" aria-labelledby="titulo-chat">
      <div className="panel-cabecera">
        <div>
          <h1 id="titulo-chat">Chat con el agente de la ferretería</h1>
          <p className="subtitulo">Cada respuesta trae su telemetría: herramientas, tokens, costo, latencia y traza.</p>
        </div>
        <div className="panel-acciones">
          {conversacionId && <span className="mono tenue">conversación {conversacionId.slice(0, 8)}</span>}
          <button type="button" className="boton-secundario" onClick={nueva} disabled={mensajes.length === 0}>
            <Icono nombre="nueva" tamano={14} /> Nueva conversación
          </button>
        </div>
      </div>

      <div className="mensajes" aria-live="polite">
        {mensajes.length === 0 && (
          <div className="vacio">
            <p>Prueba con una de estas preguntas:</p>
            <div className="sugerencias">
              {SUGERENCIAS.map((s) => (
                <button key={s} type="button" className="sugerencia" onClick={() => void enviar(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        {mensajes.map((m) => (
          <Burbuja key={m.id} mensaje={m} onVerTraza={onTraza} trazaSeleccionada={trazaSeleccionada} />
        ))}
        {esperando && (
          <div className="pensando" role="status">
            <span className="puntos" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            El agente está pensando…
          </div>
        )}
        <div ref={final} />
      </div>

      <form className="composer" onSubmit={alEnviar}>
        <label htmlFor="mensaje" className="solo-lector">
          Mensaje para el agente
        </label>
        <input
          id="mensaje"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Pregunta por un producto, el stock o un pedido…"
          maxLength={2000}
          autoComplete="off"
        />
        <button type="submit" className="boton-primario" disabled={esperando || !texto.trim()}>
          Enviar <Icono nombre="enviar" tamano={16} />
        </button>
      </form>
    </section>
  );
}
