// Formatos para mostrar números de la telemetría de forma legible.

// Centavos de dólar: dos cifras significativas ($0.0052). Dólares: con centavos ($1.89, $1,361.53).
const centavos = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumSignificantDigits: 2 });
const dolares = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });

export function costo(valor: number): string {
  if (valor === 0) return "$0";
  if (valor < 0.0001) return "< $0.0001";
  return valor < 1 ? centavos.format(valor) : dolares.format(valor);
}

export function latencia(segundos: number): string {
  return segundos < 1 ? `${Math.round(segundos * 1000)} ms` : `${segundos.toFixed(2)} s`;
}

export function tokens(entrada: number, salida: number): string {
  return `${(entrada + salida).toLocaleString("es-CO")} tokens`;
}

/** Un trace_id de verdad: 32 hex y no todo ceros (así llega sin telemetría). */
export function esTraza(traceId: string): boolean {
  return /^[0-9a-f]{32}$/.test(traceId) && !/^0+$/.test(traceId);
}

/** Enlace a la traza en Grafana (Explore con Tempo). Sin traza real o sin Grafana (demo), null. */
export function enlaceTraza(traceId: string, grafana: string): string | null {
  if (!grafana || !esTraza(traceId)) return null;
  const paneles = {
    traza: {
      datasource: "tempo",
      queries: [{ refId: "A", datasource: { type: "tempo", uid: "tempo" }, queryType: "traceql", query: traceId }],
      range: { from: "now-1h", to: "now" },
    },
  };
  return `${grafana.replace(/\/$/, "")}/explore?schemaVersion=1&panes=${encodeURIComponent(JSON.stringify(paneles))}`;
}

export function porcentaje(valor: number, decimales = 1): string {
  return `${(valor * 100).toFixed(decimales)} %`;
}
