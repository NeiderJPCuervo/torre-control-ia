// La API del agente, pero respondida con datos grabados (scripts/grabar_demo.py).
// Se instala en lugar de fetch: el resto de la consola no sabe que es un demo.

import type { RespuestaChat, Resumen, Salud, Traza } from "../api";
import grabacionReal from "./grabacion.json";

export interface Grabacion {
  /** Cuándo se grabó (ISO 8601). */
  grabado: string;
  /** Segundos entre dos fotos de /resumen al grabar. */
  intervalo_s: number;
  salud: Salud;
  chat: { pregunta: string; respuesta: RespuestaChat }[];
  trazas: Record<string, Traza>;
  resumenes: Resumen[];
}

export const GRABACION = grabacionReal as Grabacion;

/** La consola consulta /resumen cada 10 s: cada consulta avanza una foto. */
const PASO_MS = 10_000;
/** Tope a la espera simulada, para que el demo no se sienta lento. */
const ESPERA_MAX_MS = 2_500;

export const AVISO_PREGUNTA_LIBRE =
  "Este es un demo con respuestas grabadas: elige una de las preguntas sugeridas. " +
  "Para preguntar lo que quieras, corre la Torre en tu equipo con make arriba.";

/** Sin tildes, mayúsculas ni signos: «¿Hay taladro?» y «hay taladro» son la misma pregunta. */
export function normalizar(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9ñ ]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function json(cuerpo: unknown, estado = 200): Response {
  return new Response(JSON.stringify(cuerpo), { status: estado, headers: { "Content-Type": "application/json" } });
}

interface Opciones {
  /** Reloj (para las pruebas). */
  ahora?: () => number;
  /** Espera como el agente real (latencia grabada, con tope). Las pruebas usan false. */
  esperar?: boolean;
}

export function crearFetchDemo(grabacion: Grabacion = GRABACION, opciones: Opciones = {}): typeof fetch {
  const ahora = opciones.ahora ?? Date.now;
  const esperar = opciones.esperar ?? true;
  const inicio = ahora();
  const respuestas = new Map(grabacion.chat.map((c) => [normalizar(c.pregunta), c.respuesta]));

  return async (entrada, init) => {
    const url = typeof entrada === "string" ? entrada : entrada instanceof URL ? entrada.href : entrada.url;
    const ruta = new URL(url, "http://demo").pathname;

    if (ruta === "/api/salud") return json(grabacion.salud);

    if (ruta === "/api/resumen") {
      const fotos = grabacion.resumenes;
      if (fotos.length === 0) return json({ disponible: false, motivo: "La grabación no trae paneles." });
      const indice = Math.floor((ahora() - inicio) / PASO_MS) % fotos.length;
      return json(fotos[indice]);
    }

    const traza = /^\/api\/trazas\/([0-9a-f]{32})$/.exec(ruta);
    if (traza) {
      const datos = grabacion.trazas[traza[1]!];
      return datos ? json(datos) : json({ detail: "Esa traza no está en la grabación." }, 404);
    }

    if (ruta === "/api/chat" && init?.method === "POST") {
      const { mensaje, conversacion_id } = JSON.parse(String(init.body)) as {
        mensaje: string;
        conversacion_id?: string;
      };
      const grabada = respuestas.get(normalizar(mensaje));
      if (!grabada) return json({ detail: AVISO_PREGUNTA_LIBRE }, 404);
      if (esperar) {
        await new Promise((listo) => setTimeout(listo, Math.min(grabada.latencia_s * 1000, ESPERA_MAX_MS)));
      }
      return json({ ...grabada, conversacion_id: conversacion_id ?? grabada.conversacion_id });
    }

    return json({ detail: "No encontrado" }, 404);
  };
}

/** Reemplaza fetch del navegador por el del demo. Solo lo llama main.tsx en modo demo. */
export function instalarDemo(): void {
  globalThis.fetch = crearFetchDemo();
}
