import { useEffect, useState } from "react";
import { leerSalud, type Salud } from "./api";

export type EstadoSalud = { tipo: "cargando" } | { tipo: "ok"; salud: Salud } | { tipo: "caido" };

/** Consulta /salud al montar y luego cada `intervaloMs`. */
export function useSalud(intervaloMs = 10_000): EstadoSalud {
  const [estado, setEstado] = useState<EstadoSalud>({ tipo: "cargando" });

  useEffect(() => {
    let vigente = true;
    const consultar = () =>
      leerSalud()
        .then((salud) => vigente && setEstado({ tipo: "ok", salud }))
        .catch(() => vigente && setEstado({ tipo: "caido" }));
    void consultar();
    const temporizador = setInterval(consultar, intervaloMs);
    return () => {
      vigente = false;
      clearInterval(temporizador);
    };
  }, [intervaloMs]);

  return estado;
}
