// Piezas que solo aparecen en el modo demo (GitHub Pages).
import { REPO_URL } from "../config";
import { Icono } from "../componentes/Icono";

export function AvisoDemo({ grabado }: { grabado: string }) {
  const fecha = new Date(grabado).toLocaleDateString("es-CO", { day: "numeric", month: "long", year: "numeric" });
  return (
    <aside className="aviso-demo" aria-label="Sobre este demo">
      <p>
        <strong>Demo con datos grabados.</strong> Las respuestas, las trazas y los paneles salieron del stack real
        durante un simulacro de caos ({fecha}): los paneles repiten en bucle el tráfico normal, la falla y la
        recuperación. Aquí no hay servidor ni se gasta en la API.
      </p>
      <a className="boton-secundario" href={REPO_URL} target="_blank" rel="noreferrer">
        Código y cómo correrla en vivo <Icono nombre="externo" tamano={14} />
      </a>
    </aside>
  );
}

// vite.config.ts copia estas capturas de docs/img a capturas/ solo en el build del demo.
const captura = (nombre: string) => `${import.meta.env.BASE_URL}capturas/${nombre}.png`;

const CAPTURAS = [
  { src: captura("vision-general"), titulo: "Visión general", texto: "Señales doradas, SLO, calidad, trazas y logs." },
  { src: captura("guardian-slo"), titulo: "Guardián y SLO", texto: "Error budget, burn rate y la escalera de modelos." },
  { src: captura("costos"), titulo: "Costos (FinOps)", texto: "Dólares, tokens, proyección del mes e intentos de injection." },
];

export function GaleriaGrafana() {
  return (
    <section id="grafana" className="panel galeria" aria-labelledby="titulo-galeria">
      <div className="panel-cabecera">
        <div>
          <h2 id="titulo-galeria">Así se ve en Grafana</h2>
          <p className="subtitulo">
            Los dashboards como código del mismo simulacro. Las líneas verticales marcan cada paso del game day.
          </p>
        </div>
      </div>
      <div className="galeria-capturas">
        {CAPTURAS.map((c) => (
          <figure key={c.titulo}>
            <a href={c.src} target="_blank" rel="noreferrer">
              <img src={c.src} alt={`Dashboard ${c.titulo} en Grafana`} loading="lazy" />
            </a>
            <figcaption>
              <strong>{c.titulo}</strong> · {c.texto}
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}
