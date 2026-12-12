import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Resumen } from "../api";
import { RESUMEN } from "../pruebas/datos";
import { Kpis } from "./Kpis";
import { Gasto, Presupuesto } from "./Paneles";

const ok = { tipo: "ok" as const, datos: RESUMEN as Resumen };

describe("Kpis", () => {
  it("muestra cada señal con el color de su umbral", () => {
    render(<Kpis resumen={ok} />);
    expect(screen.getByText("100.8")).toHaveClass("estado-neutro");
    expect(screen.getByText("3.10 %")).toHaveClass("estado-alerta"); // entre 1 % y 5 %
    expect(screen.getByText("3.40 s")).toHaveClass("estado-error"); // sobre 3 s
    expect(screen.getByText("95 %")).toHaveClass("estado-ok"); // calidad ≥ 90 %
    expect(screen.getByText("Fuera del objetivo (< 3 s)")).toBeInTheDocument();
  });

  it("sin Prometheus muestra rayas en vez de ceros", () => {
    render(<Kpis resumen={{ tipo: "ok", datos: { disponible: false, motivo: "PROMETHEUS_URL está vacía." } }} />);
    expect(screen.getAllByText("—")).toHaveLength(5);
    expect(screen.getAllByText("Sin datos todavía")).toHaveLength(5);
  });
});

describe("Paneles", () => {
  it("presupuesto de error con disponibilidad y burn rate", () => {
    render(<Presupuesto resumen={ok} />);
    expect(screen.getByText("38 %")).toHaveClass("estado-ok");
    expect(screen.getByText(/Disponibilidad 99\.38 % · burn rate 1 h 2\.5×/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Presupuesto restante: 38 %" })).toBeInTheDocument();
  });

  it("presupuesto agotado y burn rate crítico", () => {
    const datos = { ...RESUMEN, slo: { ...RESUMEN.slo, presupuesto_restante: -0.4, burn_rate_1h: 20 } } as Resumen;
    render(<Presupuesto resumen={{ tipo: "ok", datos }} />);
    expect(screen.getByText("Agotado")).toHaveClass("estado-error");
    expect(screen.getByText(/alerta crítica/)).toBeInTheDocument();
  });

  it("sin solicitudes no inventa un presupuesto", () => {
    const datos = { ...RESUMEN, slo: { ...RESUMEN.slo, presupuesto_restante: null } } as Resumen;
    render(<Presupuesto resumen={{ tipo: "ok", datos }} />);
    expect(screen.getByText("Aún no hay solicitudes para medirlo.")).toBeInTheDocument();
  });

  it("gasto del rango y aviso de tarifa simulada", () => {
    render(<Gasto salud={{ tipo: "ok", datos: { estado: "ok", version: "0.1.0", proveedor: "simulado" } }} resumen={ok} />);
    expect(screen.getByRole("heading")).toHaveTextContent("Gasto (tarifa simulada)");
    expect(screen.getByText("$0.42")).toBeInTheDocument();
    expect(screen.getByText("$0.0021")).toBeInTheDocument();
    expect(screen.getByText("$18.50")).toBeInTheDocument();
  });

  it("mientras carga lo dice", () => {
    render(<Presupuesto resumen={{ tipo: "cargando" }} />);
    expect(screen.getByText("Cargando…")).toBeInTheDocument();
  });
});
