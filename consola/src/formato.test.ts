import { describe, expect, it } from "vitest";
import { costo, enlaceTraza, latencia, tokens } from "./formato";

describe("formato", () => {
  it("costo con dos cifras significativas y casos chicos", () => {
    expect(costo(0)).toBe("$0");
    expect(costo(0.00004)).toBe("< $0.0001");
    expect(costo(0.0004321)).toBe("$0.00043");
    expect(costo(0.38)).toBe("$0.38");
    expect(costo(1.5)).toBe("$1.50");
    expect(costo(1361.526)).toBe("$1,361.53");
  });

  it("latencia en ms bajo un segundo y en s arriba", () => {
    expect(latencia(0.084)).toBe("84 ms");
    expect(latencia(1.2149)).toBe("1.21 s");
  });

  it("tokens suma entrada y salida", () => {
    expect(tokens(300, 112)).toBe("412 tokens");
  });

  it("enlace a la traza en Grafana Explore con Tempo", () => {
    const url = enlaceTraza("4bf92f3577b34da6a3ce929d0e0e4736", "http://127.0.0.1:3000/");
    expect(url).toMatch(/^http:\/\/127\.0\.0\.1:3000\/explore\?schemaVersion=1&panes=/);
    const paneles = JSON.parse(decodeURIComponent(url!.split("panes=")[1]!));
    expect(paneles.traza.queries[0].query).toBe("4bf92f3577b34da6a3ce929d0e0e4736");
  });

  it("sin traza válida no hay enlace", () => {
    expect(enlaceTraza("0".repeat(32), "http://g")).toBeNull();
    expect(enlaceTraza("no-es-un-id", "http://g")).toBeNull();
  });
});
