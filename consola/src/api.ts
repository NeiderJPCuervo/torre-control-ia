// Cliente de la API del agente. El navegador solo conoce /api: nginx (o Vite en
// desarrollo) reenvía /api/chat y /api/salud al agente y nada más.

export type Resultado = "ok" | "bloqueada" | "error";

export interface RespuestaChat {
  respuesta: string;
  conversacion_id: string;
  resultado: Resultado;
  herramientas: string[];
  pasos: number;
  tokens: { entrada: number; salida: number };
  costo_usd: number;
  latencia_s: number;
  trace_id: string;
}

export interface Salud {
  estado: string;
  version: string;
  proveedor: string;
  guardian?: { escalones: string[]; responde: string; motivo: string };
  tope?: { gasto_hoy_usd: number; limite_usd: number; superado: boolean };
}

export type NombreSerie = "solicitudes_min" | "tasa_error" | "latencia_p95_s" | "calidad" | "injection_min";

export type Resumen =
  | { disponible: false; motivo: string }
  | {
      disponible: true;
      ventana_min: number;
      inicio: number;
      paso_s: number;
      series: Record<NombreSerie, (number | null)[]>;
      actual: Record<NombreSerie, number | null>;
      slo: {
        objetivo: number;
        disponibilidad: number | null;
        presupuesto_restante: number | null;
        burn_rate_1h: number | null;
      };
      injection_rango: number | null;
      gasto: { rango_usd: number | null; por_solicitud_usd: number | null; proyeccion_mes_usd: number | null };
    };

export interface SpanCascada {
  nombre: string;
  tipo: "http" | "agente" | "modelo" | "herramienta";
  profundidad: number;
  inicio_ms: number;
  duracion_ms: number;
  error: boolean;
}

export interface Traza {
  trace_id: string;
  duracion_ms: number;
  spans: SpanCascada[];
}

/** Un error con un mensaje listo para mostrarle a la persona. */
export class ErrorApi extends Error {
  constructor(
    message: string,
    readonly estado: number,
    readonly reintentarEn?: number,
  ) {
    super(message);
    this.name = "ErrorApi";
  }
}

type Fetch = typeof fetch;

export async function enviarMensaje(
  mensaje: string,
  opciones: { conversacionId?: string; llave?: string; fetch?: Fetch } = {},
): Promise<RespuestaChat> {
  const pedir = opciones.fetch ?? fetch;
  const encabezados: Record<string, string> = { "Content-Type": "application/json" };
  if (opciones.llave) encabezados.Authorization = `Bearer ${opciones.llave}`;
  const cuerpo = { mensaje, ...(opciones.conversacionId ? { conversacion_id: opciones.conversacionId } : {}) };

  let respuesta: Response;
  try {
    respuesta = await pedir("/api/chat", { method: "POST", headers: encabezados, body: JSON.stringify(cuerpo) });
  } catch {
    throw new ErrorApi("No hay conexión con el agente. ¿Está arriba? (make arriba)", 0);
  }
  if (respuesta.ok) return (await respuesta.json()) as RespuestaChat;
  throw await errorDesde(respuesta);
}

export async function leerSalud(pedir: Fetch = fetch): Promise<Salud> {
  const respuesta = await pedir("/api/salud");
  if (!respuesta.ok) throw new ErrorApi(`El agente respondió ${respuesta.status}`, respuesta.status);
  return (await respuesta.json()) as Salud;
}

export async function leerResumen(pedir: Fetch = fetch): Promise<Resumen> {
  const respuesta = await pedir("/api/resumen");
  if (!respuesta.ok) throw new ErrorApi(`El agente respondió ${respuesta.status}`, respuesta.status);
  return (await respuesta.json()) as Resumen;
}

/** La cascada de una traza, o null si Tempo todavía no la tiene (tarda unos 10 s). */
export async function leerTraza(traceId: string, pedir: Fetch = fetch): Promise<Traza | null> {
  const respuesta = await pedir(`/api/trazas/${traceId}`);
  if (respuesta.status === 404) return null;
  if (!respuesta.ok) throw await errorDesde(respuesta);
  return (await respuesta.json()) as Traza;
}

async function errorDesde(respuesta: Response): Promise<ErrorApi> {
  const estado = respuesta.status;
  if (estado === 401) {
    return new ErrorApi("El agente pide una llave de API. Escríbela en «Llave» arriba a la derecha.", estado);
  }
  if (estado === 429) {
    const segundos = Number(respuesta.headers.get("Retry-After") ?? "") || undefined;
    const espera = segundos ? ` Intenta de nuevo en ${segundos} s.` : "";
    return new ErrorApi(`Demasiadas peticiones seguidas.${espera}`, estado, segundos);
  }
  let detalle = "";
  try {
    const cuerpo = (await respuesta.json()) as { detail?: unknown };
    if (typeof cuerpo.detail === "string") detalle = cuerpo.detail;
  } catch {
    // Sin cuerpo JSON (por ejemplo, un 502 de nginx): basta con el código.
  }
  return new ErrorApi(detalle || `El agente respondió ${estado}.`, estado);
}
