import type { NombreSerie, Resumen } from "../api";
import { latencia, porcentaje } from "../formato";
import type { Sondeo } from "../useSondeo";
import { Minigrafica } from "./Minigrafica";

type Estado = "ok" | "alerta" | "error" | "neutro";

interface Definicion {
  serie: NombreSerie;
  titulo: string;
  formato: (v: number) => string;
  estado: (v: number) => Estado;
  nota: (v: number) => string;
}

// Los mismos umbrales que los dashboards y las alertas de Grafana.
const KPIS: Definicion[] = [
  {
    serie: "solicitudes_min",
    titulo: "Solicitudes/min",
    formato: (v) => v.toFixed(1),
    estado: () => "neutro",
    nota: () => "Ritmo del último minuto",
  },
  {
    serie: "tasa_error",
    titulo: "Tasa de error",
    formato: (v) => porcentaje(v, 2),
    estado: (v) => (v < 0.01 ? "ok" : v < 0.05 ? "alerta" : "error"),
    nota: (v) => (v < 0.05 ? "Bajo el umbral de alerta (5 %)" : "Sobre el umbral de alerta (5 %)"),
  },
  {
    serie: "latencia_p95_s",
    titulo: "Latencia p95",
    formato: latencia,
    estado: (v) => (v < 2.5 ? "ok" : v < 3 ? "alerta" : "error"),
    nota: (v) => (v < 3 ? "Dentro del objetivo (< 3 s)" : "Fuera del objetivo (< 3 s)"),
  },
  {
    serie: "calidad",
    titulo: "Calidad",
    formato: (v) => porcentaje(v, 0),
    estado: (v) => (v >= 0.9 ? "ok" : "error"),
    nota: (v) => (v >= 0.9 ? "Evaluador: SLO ≥ 90 % cumplido" : "Evaluador: bajo el SLO de 90 %"),
  },
  {
    serie: "injection_min",
    titulo: "Injection/min",
    formato: (v) => v.toFixed(1),
    estado: (v) => (v > 0 ? "alerta" : "neutro"),
    nota: () => "Bloqueados antes del modelo",
  },
];

export function Kpis({ resumen }: { resumen: Sondeo<Resumen> }) {
  const datos = resumen.tipo === "ok" && resumen.datos.disponible ? resumen.datos : null;
  return (
    <section className="kpis" aria-label="Señales doradas de los últimos 30 minutos">
      {KPIS.map((k) => {
        const valor = datos?.actual[k.serie] ?? null;
        const estado = valor === null ? "neutro" : k.estado(valor);
        return (
          <article key={k.serie} className="panel kpi">
            <h2 className="kpi-titulo">{k.titulo}</h2>
            <p className={`kpi-valor estado-${estado}`}>
              {valor === null ? "—" : k.formato(valor)}
            </p>
            <Minigrafica valores={datos?.series[k.serie] ?? []} clase={`estado-${estado}`} />
            <p className="kpi-nota">{valor === null ? "Sin datos todavía" : k.nota(valor)}</p>
          </article>
        );
      })}
    </section>
  );
}
