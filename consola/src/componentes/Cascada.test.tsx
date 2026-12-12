import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { apiFalsa, respuestaHttp, TRAZA } from "../pruebas/datos";
import { Cascada } from "./Cascada";

afterEach(() => vi.unstubAllGlobals());

describe("Cascada", () => {
  it("sin traza invita a enviar un mensaje", () => {
    render(<Cascada />);
    expect(screen.getByText(/Envía un mensaje/)).toBeInTheDocument();
  });

  it("reintenta mientras Tempo responde 404 y luego dibuja los spans", async () => {
    let llamadas = 0;
    const pedir = vi.fn(
      apiFalsa({
        [`/api/trazas/${TRAZA.trace_id}`]: () =>
          ++llamadas < 3 ? new Response("", { status: 404 }) : respuestaHttp(200, TRAZA),
      }),
    );
    vi.stubGlobal("fetch", pedir);
    render(<Cascada traceId={TRAZA.trace_id} reintentoMs={5} />);

    expect(screen.getByText(/Esperando a que la traza llegue a Tempo/)).toBeInTheDocument();
    expect(await screen.findByText("chat simulado")).toBeInTheDocument();
    expect(pedir).toHaveBeenCalledTimes(3);
    expect(screen.getByText("execute_tool consultar_stock").closest("li")).toHaveClass("tipo-error");
    expect(screen.getByText("chat simulado").closest("li")).toHaveClass("tipo-modelo");
    expect(screen.getByText("410 ms")).toBeInTheDocument();
  });

  it("se rinde tras varios intentos", async () => {
    vi.stubGlobal("fetch", vi.fn(apiFalsa({})));
    render(<Cascada traceId={TRAZA.trace_id} reintentoMs={1} />);
    expect(await screen.findByText(/La traza no llegó a Tempo/)).toBeInTheDocument();
  });

  it("muestra el error del agente si Tempo no está", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(apiFalsa({ [`/api/trazas/${TRAZA.trace_id}`]: () => respuestaHttp(503, { detail: "Tempo no está disponible" }) })),
    );
    render(<Cascada traceId={TRAZA.trace_id} />);
    expect(await screen.findByText("Tempo no está disponible")).toBeInTheDocument();
  });
});
