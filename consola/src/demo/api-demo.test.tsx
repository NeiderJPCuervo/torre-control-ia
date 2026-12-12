import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { enviarMensaje, ErrorApi, leerResumen, leerSalud, leerTraza, type Resumen } from "../api";
import App from "../App";
import { RESUMEN, SALUD, TRAZA, respuestaDeEjemplo } from "../pruebas/datos";
import { SUGERENCIAS } from "../sugerencias";
import { AVISO_PREGUNTA_LIBRE, crearFetchDemo, GRABACION, normalizar, type Grabacion } from "./api-demo";

const foto = (solicitudes: number) =>
  ({ ...RESUMEN, actual: { ...RESUMEN.actual, solicitudes_min: solicitudes } }) as Resumen;

const GRABACION_DE_PRUEBA: Grabacion = {
  grabado: "2026-12-12T23:30:00+00:00",
  intervalo_s: 20,
  salud: SALUD,
  chat: [{ pregunta: "¿Hay taladro percutor?", respuesta: respuestaDeEjemplo({ trace_id: TRAZA.trace_id }) }],
  trazas: { [TRAZA.trace_id]: TRAZA as Grabacion["trazas"][string] },
  resumenes: [foto(10), foto(20), foto(30)],
};

afterEach(() => vi.unstubAllGlobals());

describe("API del demo", () => {
  it("responde las preguntas grabadas sin importar tildes, mayúsculas ni signos", async () => {
    const pedir = crearFetchDemo(GRABACION_DE_PRUEBA, { esperar: false });
    const datos = await enviarMensaje("hay TALADRO percutor", { conversacionId: "mia", fetch: pedir });
    expect(datos.respuesta).toBe("Sí, quedan 6 taladros percutores.");
    expect(datos.conversacion_id).toBe("mia");
    expect(normalizar("¿Cuánto cuesta la pintura?")).toBe("cuanto cuesta la pintura");
  });

  it("a una pregunta libre contesta que el demo es una grabación", async () => {
    const pedir = crearFetchDemo(GRABACION_DE_PRUEBA, { esperar: false });
    const error = await enviarMensaje("¿Venden tejas?", { fetch: pedir }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ErrorApi);
    expect((error as ErrorApi).message).toBe(AVISO_PREGUNTA_LIBRE);
  });

  it("repite las fotos de /resumen en bucle, una cada 10 s", async () => {
    let reloj = 0;
    const pedir = crearFetchDemo(GRABACION_DE_PRUEBA, { ahora: () => reloj, esperar: false });
    const solicitudes = async () => {
      const r = await leerResumen(pedir);
      return r.disponible ? r.actual.solicitudes_min : null;
    };
    expect(await solicitudes()).toBe(10);
    reloj = 10_000;
    expect(await solicitudes()).toBe(20);
    reloj = 35_000;
    expect(await solicitudes()).toBe(10);
  });

  it("sirve /salud y las trazas grabadas; una traza desconocida es 404", async () => {
    const pedir = crearFetchDemo(GRABACION_DE_PRUEBA, { esperar: false });
    expect(await leerSalud(pedir)).toEqual(SALUD);
    expect((await leerTraza(TRAZA.trace_id, pedir))?.spans).toHaveLength(TRAZA.spans.length);
    expect(await leerTraza("f".repeat(32), pedir)).toBeNull();
  });

  it("la consola completa funciona sobre el demo: pregunta, telemetría y cascada", async () => {
    vi.stubGlobal("fetch", crearFetchDemo(GRABACION_DE_PRUEBA, { esperar: false }));
    render(<App />);
    await userEvent.type(screen.getByLabelText("Mensaje para el agente"), "¿Hay taladro percutor?{Enter}");
    const telemetria = await screen.findByRole("list", { name: "Telemetría de la respuesta" });
    expect(within(telemetria).getByText("buscar_producto")).toBeInTheDocument();
    expect(await screen.findByText(/Cascada de la traza · /)).toBeInTheDocument();
  });
});

describe("La grabación publicada (grabacion.json)", () => {
  it("trae las sugerencias de la consola, cada respuesta con su traza, y paneles", () => {
    const preguntas = GRABACION.chat.map((c) => c.pregunta);
    for (const sugerencia of SUGERENCIAS) expect(preguntas).toContain(sugerencia);
    for (const { respuesta } of GRABACION.chat) {
      expect(GRABACION.trazas[respuesta.trace_id]?.spans.length).toBeGreaterThan(0);
    }
    expect(GRABACION.resumenes.length).toBeGreaterThan(10);
    expect(GRABACION.resumenes.every((r) => r.disponible)).toBe(true);
    expect(GRABACION.chat.some((c) => c.respuesta.resultado === "bloqueada")).toBe(true);
  });
});
