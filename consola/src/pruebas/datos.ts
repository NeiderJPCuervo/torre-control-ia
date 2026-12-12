import type { RespuestaChat } from "../api";

export function respuestaDeEjemplo(cambios: Partial<RespuestaChat> = {}): RespuestaChat {
  return {
    respuesta: "Sí, quedan 6 taladros percutores.",
    conversacion_id: "conv-123456789",
    resultado: "ok",
    herramientas: ["buscar_producto", "consultar_stock"],
    pasos: 3,
    tokens: { entrada: 300, salida: 112 },
    costo_usd: 0.0004,
    latencia_s: 1.21,
    trace_id: "4bf92f3577b34da6a3ce929d0e0e4736",
    ...cambios,
  };
}

export function respuestaHttp(estado: number, cuerpo: unknown, encabezados: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(cuerpo), { status: estado, headers: { "Content-Type": "application/json", ...encabezados } });
}

/** Un fetch falso que responde según la ruta: { "/api/salud": cuerpo, ... }. */
export function apiFalsa(rutas: Record<string, unknown | (() => Response)>) {
  return async (url: RequestInfo | URL): Promise<Response> => {
    const ruta = String(url);
    const respuesta = rutas[ruta];
    if (respuesta === undefined) return new Response("", { status: 404 });
    return typeof respuesta === "function" ? (respuesta as () => Response)() : respuestaHttp(200, respuesta);
  };
}

export const SALUD = { estado: "ok", version: "0.1.0", proveedor: "simulado" };

const serie = (valores: (number | null)[]) => [...Array(31 - valores.length).fill(null), ...valores];

export const RESUMEN = {
  disponible: true,
  ventana_min: 30,
  inicio: 1_800_000_000 - 1800,
  paso_s: 60,
  series: {
    solicitudes_min: serie([80, 90, 100.8]),
    tasa_error: serie([0, 0.02, 0.031]),
    latencia_p95_s: serie([1.2, 3.4]),
    calidad: serie([1, 0.95]),
    injection_min: serie([0, 0]),
  },
  actual: { solicitudes_min: 100.8, tasa_error: 0.031, latencia_p95_s: 3.4, calidad: 0.95, injection_min: 0 },
  slo: { objetivo: 0.99, disponibilidad: 0.9938, presupuesto_restante: 0.38, burn_rate_1h: 2.5 },
  injection_rango: 4,
  gasto: { rango_usd: 0.42, por_solicitud_usd: 0.0021, proyeccion_mes_usd: 18.5 },
};

export const TRAZA = {
  trace_id: "4bf92f3577b34da6a3ce929d0e0e4736",
  duracion_ms: 1210,
  spans: [
    { nombre: "POST /chat", tipo: "http", profundidad: 0, inicio_ms: 0, duracion_ms: 1210, error: false },
    { nombre: "invoke_agent asistente-ferreteria", tipo: "agente", profundidad: 1, inicio_ms: 5, duracion_ms: 1195, error: false },
    { nombre: "chat simulado", tipo: "modelo", profundidad: 2, inicio_ms: 10, duracion_ms: 410, error: false },
    { nombre: "execute_tool consultar_stock", tipo: "herramienta", profundidad: 2, inicio_ms: 430, duracion_ms: 84, error: true },
  ],
};
