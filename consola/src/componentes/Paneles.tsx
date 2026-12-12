import type { Resumen, Salud } from "../api";
import { costo, porcentaje } from "../formato";
import type { Sondeo } from "../useSondeo";
import { Barra } from "./Barra";

type DatosResumen = Extract<Resumen, { disponible: true }>;

function SinDatos({ resumen }: { resumen: Sondeo<Resumen> }) {
  if (resumen.tipo === "cargando") return <p className="tenue">Cargando…</p>;
  const motivo = resumen.tipo === "ok" && !resumen.datos.disponible ? resumen.datos.motivo : "El agente no responde.";
  return <p className="tenue">Sin datos de Prometheus. {motivo}</p>;
}

function datosDe(resumen: Sondeo<Resumen>): DatosResumen | null {
  return resumen.tipo === "ok" && resumen.datos.disponible ? resumen.datos : null;
}

export function Presupuesto({ resumen }: { resumen: Sondeo<Resumen> }) {
  const datos = datosDe(resumen);
  const slo = datos?.slo;
  const restante = slo?.presupuesto_restante ?? null;
  const estado = restante === null ? "neutro" : restante > 0.25 ? "ok" : restante > 0 ? "alerta" : "error";
  return (
    <section className="panel lateral" aria-labelledby="titulo-presupuesto">
      <h2 id="titulo-presupuesto">Presupuesto de error · SLO {slo ? porcentaje(slo.objetivo, 0) : "99 %"}</h2>
      {!datos ? (
        <SinDatos resumen={resumen} />
      ) : restante === null ? (
        <p className="tenue">Aún no hay solicitudes para medirlo.</p>
      ) : (
        <>
          <p className="cifra">
            <span className={`cifra-valor estado-${estado}`}>{restante > 0 ? porcentaje(restante, 0) : "Agotado"}</span>
            <span className="tenue">restante en 30 días</span>
          </p>
          <Barra fraccion={restante} clase={`estado-${estado}`} etiqueta={`Presupuesto restante: ${porcentaje(Math.max(restante, 0), 0)}`} />
          <p className="tenue">
            Disponibilidad {slo?.disponibilidad != null ? porcentaje(slo.disponibilidad, 2) : "—"} · burn rate 1 h{" "}
            {slo?.burn_rate_1h != null ? `${slo.burn_rate_1h.toFixed(1)}×` : "—"}
            {slo?.burn_rate_1h != null && slo.burn_rate_1h > 14.4 ? " (alerta crítica)" : ""}
          </p>
        </>
      )}
    </section>
  );
}

export function Guardian({ salud }: { salud: Sondeo<Salud> }) {
  const guardian = salud.tipo === "ok" ? salud.datos.guardian : undefined;
  return (
    <section className="panel lateral" aria-labelledby="titulo-guardian">
      <h2 id="titulo-guardian">Modo guardián</h2>
      {!guardian ? (
        <p className="tenue">
          Apagado: vigila la escalera de modelos de pago. Se enciende con <code>make claude</code>.
        </p>
      ) : (
        <>
          <ol className="escalera">
            {guardian.escalones.map((modelo, i) => {
              const responde = modelo === guardian.responde;
              return (
                <li key={`${modelo}-${i}`} className={responde ? "escalon escalon-activo" : "escalon"}>
                  <span className="mono tenue">{i + 1}</span>
                  <span className="escalon-modelo mono">{modelo}</span>
                  <span className="escalon-estado">{responde ? "responde" : "en espera"}</span>
                </li>
              );
            })}
          </ol>
          {guardian.motivo && <p className="aviso-alerta">Bajó de escalón: {guardian.motivo}</p>}
        </>
      )}
    </section>
  );
}

export function Gasto({ salud, resumen }: { salud: Sondeo<Salud>; resumen: Sondeo<Resumen> }) {
  const tope = salud.tipo === "ok" ? salud.datos.tope : undefined;
  const simulado = salud.tipo === "ok" && salud.datos.proveedor === "simulado";
  const gasto = datosDe(resumen)?.gasto;
  return (
    <section className="panel lateral" aria-labelledby="titulo-gasto">
      <h2 id="titulo-gasto">Gasto{simulado ? " (tarifa simulada)" : ""}</h2>
      {tope && (
        <>
          <p className="cifra">
            <span className={`cifra-valor ${tope.superado ? "estado-error" : ""}`}>{costo(tope.gasto_hoy_usd)}</span>
            <span className="tenue">de {costo(tope.limite_usd)} hoy</span>
          </p>
          <Barra
            fraccion={tope.limite_usd ? tope.gasto_hoy_usd / tope.limite_usd : 0}
            clase={tope.superado ? "estado-error" : "estado-info"}
            etiqueta={`Tope del día usado: ${porcentaje(tope.limite_usd ? tope.gasto_hoy_usd / tope.limite_usd : 0, 0)}`}
          />
        </>
      )}
      {gasto ? (
        <dl className="datos">
          <div>
            <dt>Últimos 30 min</dt>
            <dd>{gasto.rango_usd != null ? costo(gasto.rango_usd) : "—"}</dd>
          </div>
          <div>
            <dt>Por solicitud</dt>
            <dd>{gasto.por_solicitud_usd != null ? costo(gasto.por_solicitud_usd) : "—"}</dd>
          </div>
          <div>
            <dt>Proyección del mes</dt>
            <dd>{gasto.proyeccion_mes_usd != null ? costo(gasto.proyeccion_mes_usd) : "—"}</dd>
          </div>
        </dl>
      ) : (
        !tope && <SinDatos resumen={resumen} />
      )}
    </section>
  );
}
