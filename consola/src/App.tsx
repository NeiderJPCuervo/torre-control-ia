import { useState } from "react";
import { Cascada } from "./componentes/Cascada";
import { Chat } from "./componentes/Chat";
import { Encabezado } from "./componentes/Encabezado";
import { Kpis } from "./componentes/Kpis";
import { MODO_DEMO } from "./config";
import { AvisoDemo, GaleriaGrafana } from "./demo/Demo";
import { GRABACION } from "./demo/api-demo";
import { Gasto, Guardian, Presupuesto } from "./componentes/Paneles";
import { useResumen, useSalud } from "./useSondeo";

const CLAVE_LLAVE = "torre.llave";

export default function App() {
  const salud = useSalud();
  const resumen = useResumen();
  // sessionStorage y no localStorage: la llave se olvida al cerrar la pestaña.
  const [llave, setLlave] = useState(() => sessionStorage.getItem(CLAVE_LLAVE) ?? "");
  const [traza, setTraza] = useState<string>();

  const guardarLlave = (nueva: string) => {
    setLlave(nueva);
    if (nueva) sessionStorage.setItem(CLAVE_LLAVE, nueva);
    else sessionStorage.removeItem(CLAVE_LLAVE);
  };

  return (
    <div className="app">
      <Encabezado salud={salud} llave={llave} onLlave={guardarLlave} />
      <main className="contenido">
        {MODO_DEMO && <AvisoDemo grabado={GRABACION.grabado} />}
        <Kpis resumen={resumen} />
        <div className="principal">
          <Chat llave={llave} onTraza={setTraza} trazaSeleccionada={traza} />
          <aside className="laterales" aria-label="Estado del servicio">
            <Presupuesto resumen={resumen} />
            <Guardian salud={salud} />
            <Gasto salud={salud} resumen={resumen} />
          </aside>
        </div>
        <Cascada key={traza ?? "vacia"} traceId={traza} />
        {MODO_DEMO && <GaleriaGrafana />}
      </main>
    </div>
  );
}
