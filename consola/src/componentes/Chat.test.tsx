import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { respuestaDeEjemplo, respuestaHttp } from "../pruebas/datos";
import { SUGERENCIAS } from "../sugerencias";
import { Chat } from "./Chat";

function simularAgente(...respuestas: Response[]) {
  const pedir = vi.fn();
  for (const r of respuestas) pedir.mockResolvedValueOnce(r);
  vi.stubGlobal("fetch", pedir);
  return pedir;
}

afterEach(() => vi.unstubAllGlobals());

describe("Chat", () => {
  it("muestra la respuesta con su telemetría y el enlace a la traza", async () => {
    simularAgente(respuestaHttp(200, respuestaDeEjemplo()));
    render(<Chat llave="" />);

    await userEvent.type(screen.getByLabelText("Mensaje para el agente"), "¿Hay taladro percutor?{enter}");

    expect(await screen.findByText("Sí, quedan 6 taladros percutores.")).toBeInTheDocument();
    expect(screen.getByText("¿Hay taladro percutor?")).toBeInTheDocument();
    expect(screen.getByText("consultar_stock")).toBeInTheDocument();
    expect(screen.getByText("412 tokens")).toBeInTheDocument();
    expect(screen.getByText("1.21 s · 3 pasos")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /ver traza/i })).toHaveAttribute("href", expect.stringContaining("explore"));
  });

  it("mantiene la conversación entre mensajes y la reinicia con «Nueva conversación»", async () => {
    const pedir = simularAgente(
      respuestaHttp(200, respuestaDeEjemplo()),
      respuestaHttp(200, respuestaDeEjemplo({ respuesta: "Segunda" })),
      respuestaHttp(200, respuestaDeEjemplo({ respuesta: "Tercera" })),
    );
    render(<Chat llave="" />);
    const caja = screen.getByLabelText("Mensaje para el agente");

    await userEvent.type(caja, "uno{enter}");
    await screen.findByText(/quedan 6/);
    await userEvent.type(caja, "dos{enter}");
    await screen.findByText("Segunda");
    expect(JSON.parse(pedir.mock.calls[1]![1].body).conversacion_id).toBe("conv-123456789");

    await userEvent.click(screen.getByRole("button", { name: /nueva conversación/i }));
    expect(screen.queryByText("Segunda")).not.toBeInTheDocument();
    await userEvent.type(caja, "tres{enter}");
    await screen.findByText("Tercera");
    expect(JSON.parse(pedir.mock.calls[2]![1].body)).not.toHaveProperty("conversacion_id");
  });

  it("una sugerencia se envía con un clic y marca los bloqueos", async () => {
    simularAgente(respuestaHttp(200, respuestaDeEjemplo({ resultado: "bloqueada", herramientas: [], respuesta: "No puedo." })));
    render(<Chat llave="" />);

    await userEvent.click(screen.getByRole("button", { name: SUGERENCIAS[3] }));

    expect(await screen.findByText("bloqueada por seguridad")).toBeInTheDocument();
    expect(screen.getByText(/el modelo no se llamó/)).toBeInTheDocument();
    expect(screen.queryByText(/\d tokens/)).not.toBeInTheDocument();
  });

  it("muestra los errores del agente como aviso", async () => {
    simularAgente(respuestaHttp(401, { detail: "Falta la llave" }));
    render(<Chat llave="" />);

    await userEvent.type(screen.getByLabelText("Mensaje para el agente"), "hola{enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent(/llave de API/);
  });

  it("no envía mensajes vacíos", async () => {
    const pedir = simularAgente();
    render(<Chat llave="" />);
    expect(screen.getByRole("button", { name: /enviar/i })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Mensaje para el agente"), "   {enter}");
    expect(pedir).not.toHaveBeenCalled();
  });
});
