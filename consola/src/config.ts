// Dónde abre el navegador Grafana. En local, el puerto publicado por compose.
// Para otro entorno: VITE_GRAFANA_URL=https://... npm run build
export const GRAFANA_URL: string = import.meta.env.VITE_GRAFANA_URL ?? "http://127.0.0.1:3000";
