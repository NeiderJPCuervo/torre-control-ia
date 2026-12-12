// Formatos para mostrar números de la telemetría de forma legible.

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumSignificantDigits: 2 });

export function costo(valor: number): string {
  if (valor === 0) return "$0";
  if (valor < 0.0001) return "< $0.0001";
  return usd.format(valor);
}

export function latencia(segundos: number): string {
  return segundos < 1 ? `${Math.round(segundos * 1000)} ms` : `${segundos.toFixed(2)} s`;
}

export function tokens(entrada: number, salida: number): string {
  return `${(entrada + salida).toLocaleString("es-CO")} tokens`;
}

/** Enlace a la traza en Grafana (Explore con Tempo). Sin traza real, null. */
export function enlaceTraza(traceId: string, grafana: string): string | null {
  if (!/^[0-9a-f]{32}$/.test(traceId) || /^0+$/.test(traceId)) return null;
  const paneles = {
    traza: {
      datasource: "tempo",
      queries: [{ refId: "A", datasource: { type: "tempo", uid: "tempo" }, queryType: "traceql", query: traceId }],
      range: { from: "now-1h", to: "now" },
    },
  };
  return `${grafana.replace(/\/$/, "")}/explore?schemaVersion=1&panes=${encodeURIComponent(JSON.stringify(paneles))}`;
}
