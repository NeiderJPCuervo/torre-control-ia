import { useState } from "react";
import { Chat } from "./componentes/Chat";
import { Encabezado } from "./componentes/Encabezado";
import { useSalud } from "./useSalud";

const CLAVE_LLAVE = "torre.llave";

export default function App() {
  const salud = useSalud();
  // sessionStorage y no localStorage: la llave se olvida al cerrar la pestaña.
  const [llave, setLlave] = useState(() => sessionStorage.getItem(CLAVE_LLAVE) ?? "");

  const guardarLlave = (nueva: string) => {
    setLlave(nueva);
    if (nueva) sessionStorage.setItem(CLAVE_LLAVE, nueva);
    else sessionStorage.removeItem(CLAVE_LLAVE);
  };

  return (
    <div className="app">
      <Encabezado salud={salud} llave={llave} onLlave={guardarLlave} />
      <main className="contenido">
        <Chat llave={llave} />
      </main>
    </div>
  );
}
