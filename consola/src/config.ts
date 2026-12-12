// Modo demo (npm run build:demo): la consola responde con datos grabados de un
// simulacro real (src/demo/grabacion.json), sin agente ni servidor. Es lo que se
// publica en GitHub Pages.
export const MODO_DEMO: boolean = import.meta.env.VITE_DEMO === "1";

// Dónde abre el navegador Grafana. En local, el puerto publicado por compose.
// Para otro entorno: VITE_GRAFANA_URL=https://... npm run build
// En el demo no hay Grafana: vacío, y la consola muestra capturas en su lugar.
export const GRAFANA_URL: string = MODO_DEMO ? "" : (import.meta.env.VITE_GRAFANA_URL ?? "http://127.0.0.1:3000");

// Enlace al código para quien llegue al demo desde el portafolio.
export const REPO_URL: string = import.meta.env.VITE_REPO_URL ?? "https://github.com/NeiderJPCuervo/torre-control-ia";
