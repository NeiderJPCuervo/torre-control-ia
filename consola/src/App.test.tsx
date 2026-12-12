import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { apiFalsa, RESUMEN, respuestaDeEjemplo, respuestaHttp, SALUD, TRAZA } from "./pruebas/datos";

afterEach(() => vi.unstubAllGlobals());

describe("App", () => {
  it("muestra el modelo que responde, el guardián y el tope del día desde /salud", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        apiFalsa({
          "/api/salud": {
            ...SALUD,
            proveedor: "claude",
            guardian: { escalones: ["claude-opus-5-5", "claude-haiku-5-5"], responde: "claude-haiku-5-5", motivo: "p95 de 4 s" },
            tope: { gasto_hoy_usd: 0.38, limite_usd: 2, superado: false },
          },
          "/api/resumen": RESUMEN,
        }),
      ),
    );
    render(<App />);
    const encabezado = screen.getByRole("banner");
    expect(await within(encabezado).findByText("claude-haiku-5-5")).toBeInTheDocument();
    expect(within(encabezado).getByText("$0.38 / $2.00")).toBeInTheDocument();
    expect(within(encabezado).getByText(/Operativo · v0\.1\.0/)).toBeInTheDocument();

    const guardian = screen.getByRole("region", { name: "Modo guardián" });
    expect(within(guardian).getByText("claude-opus-5-5").closest("li")).toHaveTextContent("en espera");
    expect(within(guardian).getByText("claude-haiku-5-5").closest("li")).toHaveTextContent("responde");
    expect(within(guardian).getByText(/Bajó de escalón: p95 de 4 s/)).toBeInTheDocument();
    expect(screen.getByText("de $2.00 hoy")).toBeInTheDocument();
  });

  it("avisa cuando el agente no responde", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<App />);
    expect(await screen.findByText(/Agente sin conexión/)).toBeInTheDocument();
    expect(await screen.findAllByText(/Sin datos de Prometheus/)).not.toHaveLength(0);
  });

  it("guarda la llave solo en la pestaña (sessionStorage)", async () => {
    vi.stubGlobal("fetch", vi.fn(apiFalsa({ "/api/salud": SALUD, "/api/resumen": RESUMEN })));
    render(<App />);
    await userEvent.type(screen.getByLabelText(/Llave de API/), "abc");
    expect(sessionStorage.getItem("torre.llave")).toBe("abc");
    expect(localStorage.getItem("torre.llave")).toBeNull();
  });

  it("cada respuesta nueva muestra su cascada", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        apiFalsa({
          "/api/salud": SALUD,
          "/api/resumen": RESUMEN,
          "/api/chat": () => respuestaHttp(200, respuestaDeEjemplo()),
          [`/api/trazas/${TRAZA.trace_id}`]: TRAZA,
        }),
      ),
    );
    render(<App />);
    await userEvent.type(screen.getByLabelText("Mensaje para el agente"), "¿Hay taladro?{enter}");

    const cascada = screen.getByRole("region", { name: /Cascada de la traza/ });
    expect(await within(cascada).findByText("execute_tool consultar_stock")).toBeInTheDocument();
    expect(within(cascada).getByRole("heading")).toHaveTextContent("1.21 s");
    expect(within(cascada).getByText("(con error)", { exact: false })).toBeInTheDocument();
    expect(within(cascada).getByRole("link", { name: /Abrir en Grafana/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Ver traza/ })).toHaveAttribute("aria-pressed", "true");
  });
});
