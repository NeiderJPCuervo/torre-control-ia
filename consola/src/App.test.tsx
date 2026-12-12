import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { respuestaHttp } from "./pruebas/datos";

afterEach(() => vi.unstubAllGlobals());

describe("App", () => {
  it("muestra el modelo que responde y el tope del día desde /salud", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respuestaHttp(200, {
          estado: "ok",
          version: "0.1.0",
          proveedor: "claude",
          guardian: { escalones: ["claude-opus-5-5", "claude-haiku-5-5"], responde: "claude-haiku-5-5", motivo: "p95" },
          tope: { gasto_hoy_usd: 0.38, limite_usd: 2, superado: false },
        }),
      ),
    );
    render(<App />);
    expect(await screen.findByText("claude-haiku-5-5")).toBeInTheDocument();
    expect(screen.getByText("$0.38 / $2")).toBeInTheDocument();
    expect(screen.getByText(/Operativo · v0\.1\.0/)).toBeInTheDocument();
  });

  it("avisa cuando el agente no responde", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<App />);
    expect(await screen.findByText(/Agente sin conexión/)).toBeInTheDocument();
  });

  it("guarda la llave solo en la pestaña (sessionStorage)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(respuestaHttp(200, { estado: "ok", version: "0.1.0", proveedor: "simulado" })));
    render(<App />);
    await userEvent.type(screen.getByLabelText(/Llave de API/), "abc");
    expect(sessionStorage.getItem("torre.llave")).toBe("abc");
    expect(localStorage.getItem("torre.llave")).toBeNull();
  });
});
