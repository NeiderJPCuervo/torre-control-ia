import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Minigrafica } from "./Minigrafica";

describe("Minigrafica", () => {
  it("corta la línea en los huecos sin datos", () => {
    const { container } = render(<Minigrafica valores={[1, 2, null, 3, 4]} clase="estado-ok" />);
    expect(container.querySelectorAll("polyline")).toHaveLength(2);
    expect(container.querySelector("svg")).toHaveClass("estado-ok");
  });

  it("con menos de dos puntos no dibuja nada", () => {
    const { container } = render(<Minigrafica valores={[null, 5]} />);
    expect(container.querySelector("svg")).toBeNull();
  });
});
