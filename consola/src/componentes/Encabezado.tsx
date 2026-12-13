import { GRAFANA_URL, MODO_DEMO } from "../config";
import { costo } from "../formato";
import type { Salud } from "../api";
import type { Sondeo } from "../useSondeo";
import { Icono } from "./Icono";

interface Props {
  salud: Sondeo<Salud>;
  llave: string;
  onLlave: (llave: string) => void;
}

export function Encabezado({ salud, llave, onLlave }: Props) {
  return (
    <header className="encabezado">
      <div className="marca">
        <span className="marca-icono">
          <Icono nombre="torre" tamano={24} />
        </span>
        <span className="marca-nombre">Torre de Control IA</span>
      </div>

      <div className="encabezado-derecha">
        <EstadoAgente salud={salud} />
        {MODO_DEMO ? (
          <>
            <span className="pildora pildora-alerta">Demo grabada</span>
            <a className="boton-secundario" href="#grafana">
              Grafana (capturas)
            </a>
          </>
        ) : (
          <>
            <Llave llave={llave} onLlave={onLlave} />
            <a className="boton-secundario" href={GRAFANA_URL} target="_blank" rel="noreferrer">
              Grafana <Icono nombre="externo" tamano={14} />
            </a>
          </>
        )}
      </div>
    </header>
  );
}

function Llave({ llave, onLlave }: Pick<Props, "llave" | "onLlave">) {
  return (
    <details className="llave">
      <summary>
        <Icono nombre="llave" tamano={16} />
        Llave{llave ? " ✓" : ""}
      </summary>
      <div className="llave-panel">
        <label htmlFor="llave">Llave de API del agente (solo si configuraste AGENTE_LLAVE)</label>
        <input
          id="llave"
          type="password"
          autoComplete="off"
          value={llave}
          onChange={(e) => onLlave(e.target.value.trim())}
          placeholder="Pega aquí la llave"
        />
        <p className="ayuda">Se guarda solo en esta pestaña y se borra al cerrarla.</p>
      </div>
    </details>
  );
}

function EstadoAgente({ salud }: { salud: Sondeo<Salud> }) {
  if (salud.tipo === "cargando") return <span className="pildora">Conectando…</span>;
  if (salud.tipo === "caido") {
    return (
      <span className="pildora pildora-error" role="status">
        <span className="punto" /> Agente sin conexión
      </span>
    );
  }
  const { proveedor, version, guardian, tope } = salud.datos;
  const modelo = guardian?.responde ?? proveedor;
  return (
    <>
      <span className="pildora mono" title="Modelo que está respondiendo">
        {modelo}
      </span>
      {tope && (
        <span className={`pildora ${tope.superado ? "pildora-alerta" : ""}`} title="Gasto real de hoy frente al tope">
          {costo(tope.gasto_hoy_usd)} / {costo(tope.limite_usd)}
        </span>
      )}
      <span className="pildora pildora-ok" role="status">
        <span className="punto" /> Operativo · v{version}
      </span>
    </>
  );
}
