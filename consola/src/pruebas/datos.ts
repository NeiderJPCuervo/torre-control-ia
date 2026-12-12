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
