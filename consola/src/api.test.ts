import { describe, expect, it, vi } from "vitest";
import { enviarMensaje, ErrorApi, leerResumen, leerSalud, leerTraza } from "./api";
import { respuestaDeEjemplo, respuestaHttp } from "./pruebas/datos";

describe("enviarMensaje", () => {
  it("envía el mensaje, la conversación y la llave al endpoint /api/chat", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(200, respuestaDeEjemplo()));
    const datos = await enviarMensaje("¿Hay taladro?", { conversacionId: "c-1", llave: "secreta", fetch: pedir });

    expect(datos.herramientas).toEqual(["buscar_producto", "consultar_stock"]);
    const [url, init] = pedir.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/chat");
    expect(init.headers).toMatchObject({ Authorization: "Bearer secreta" });
    expect(JSON.parse(init.body as string)).toEqual({ mensaje: "¿Hay taladro?", conversacion_id: "c-1" });
  });

  it("sin llave ni conversación no manda esos campos", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(200, respuestaDeEjemplo()));
    await enviarMensaje("hola", { fetch: pedir });
    const [, init] = pedir.mock.calls[0] as [string, RequestInit];
    expect(init.headers).not.toHaveProperty("Authorization");
    expect(JSON.parse(init.body as string)).toEqual({ mensaje: "hola" });
  });

  it("explica el 401 pidiendo la llave", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(401, { detail: "Falta la llave" }));
    await expect(enviarMensaje("hola", { fetch: pedir })).rejects.toThrow(/llave de API/);
  });

  it("en un 429 dice cuántos segundos esperar (Retry-After)", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(429, {}, { "Retry-After": "12" }));
    const error = (await enviarMensaje("hola", { fetch: pedir }).catch((e: unknown) => e)) as ErrorApi;
    expect(error).toBeInstanceOf(ErrorApi);
    expect(error.reintentarEn).toBe(12);
    expect(error.message).toContain("12 s");
  });

  it("muestra el detalle del agente en un 503", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(503, { detail: "El modelo no está disponible." }));
    await expect(enviarMensaje("hola", { fetch: pedir })).rejects.toThrow("El modelo no está disponible.");
  });

  it("sin cuerpo JSON (502 de nginx) usa el código", async () => {
    const pedir = vi.fn().mockResolvedValue(new Response("<html>Bad Gateway</html>", { status: 502 }));
    await expect(enviarMensaje("hola", { fetch: pedir })).rejects.toThrow("El agente respondió 502.");
  });

  it("si la red falla, sugiere levantar el agente", async () => {
    const pedir = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(enviarMensaje("hola", { fetch: pedir })).rejects.toThrow(/make arriba/);
  });
});

describe("leerSalud", () => {
  it("devuelve el estado del agente", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(200, { estado: "ok", version: "0.1.0", proveedor: "simulado" }));
    await expect(leerSalud(pedir)).resolves.toMatchObject({ proveedor: "simulado" });
    expect(pedir).toHaveBeenCalledWith("/api/salud");
  });

  it("falla si el agente no responde 200", async () => {
    const pedir = vi.fn().mockResolvedValue(new Response("", { status: 502 }));
    await expect(leerSalud(pedir)).rejects.toBeInstanceOf(ErrorApi);
  });
});

describe("leerResumen y leerTraza", () => {
  it("leerResumen usa /api/resumen", async () => {
    const pedir = vi.fn().mockResolvedValue(respuestaHttp(200, { disponible: false, motivo: "x" }));
    await expect(leerResumen(pedir)).resolves.toEqual({ disponible: false, motivo: "x" });
    expect(pedir).toHaveBeenCalledWith("/api/resumen");
  });

  it("leerResumen falla con un código distinto de 200", async () => {
    await expect(leerResumen(vi.fn().mockResolvedValue(new Response("", { status: 500 })))).rejects.toBeInstanceOf(ErrorApi);
  });

  it("leerTraza devuelve null mientras Tempo no la tiene", async () => {
    const pedir = vi.fn().mockResolvedValue(new Response("", { status: 404 }));
    await expect(leerTraza("ab".repeat(16), pedir)).resolves.toBeNull();
    expect(pedir).toHaveBeenCalledWith(`/api/trazas/${"ab".repeat(16)}`);
  });
});
