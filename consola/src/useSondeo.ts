import { useEffect, useState } from "react";
import { leerResumen, leerSalud, type Resumen, type Salud } from "./api";

export type Sondeo<T> = { tipo: "cargando" } | { tipo: "ok"; datos: T } | { tipo: "caido" };

/** Llama a `leer` al montar y luego cada `intervaloMs` (la telemetría llega cada 10 s). */
export function useSondeo<T>(leer: () => Promise<T>, intervaloMs = 10_000): Sondeo<T> {
  const [estado, setEstado] = useState<Sondeo<T>>({ tipo: "cargando" });

  useEffect(() => {
    let vigente = true;
    const consultar = () =>
      leer()
        .then((datos) => vigente && setEstado({ tipo: "ok", datos }))
        .catch(() => vigente && setEstado({ tipo: "caido" }));
    void consultar();
    const temporizador = setInterval(consultar, intervaloMs);
    return () => {
      vigente = false;
      clearInterval(temporizador);
    };
  }, [leer, intervaloMs]);

  return estado;
}

// Funciones estables (fuera de los componentes) para que el efecto no se reinicie.
const salud = () => leerSalud();
const resumen = () => leerResumen();

export const useSalud = (): Sondeo<Salud> => useSondeo(salud);
export const useResumen = (): Sondeo<Resumen> => useSondeo(resumen);
