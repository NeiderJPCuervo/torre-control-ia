/// <reference types="vitest/config" />
import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// En desarrollo (npm run dev) Vite reenvía /api al agente, igual que nginx en el
// contenedor: el navegador siempre habla con el mismo origen y no hace falta CORS.
const agente = process.env.AGENTE_URL ?? "http://127.0.0.1:8010";

// El demo (--mode demo) muestra las capturas de Grafana de docs/img en capturas/.
// Con un plugin y no con import: así no entran al build normal de la consola.
const CAPTURAS = ["vision-general.png", "guardian-slo.png", "costos.png"];
const captura = (nombre: string) => readFileSync(new URL(`../docs/img/${nombre}`, import.meta.url));

function capturasDemo(): Plugin {
  return {
    name: "torre-capturas-demo",
    generateBundle() {
      for (const nombre of CAPTURAS) {
        this.emitFile({ type: "asset", fileName: `capturas/${nombre}`, source: captura(nombre) });
      }
    },
    configureServer(servidor) {
      servidor.middlewares.use("/capturas", (peticion, respuesta, siguiente) => {
        const nombre = peticion.url?.slice(1) ?? "";
        if (!CAPTURAS.includes(nombre)) return siguiente();
        respuesta.setHeader("Content-Type", "image/png");
        respuesta.end(captura(nombre));
      });
    },
  };
}

export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(mode === "demo" ? [capturasDemo()] : [])],
  server: {
    port: 5173,
    proxy: {
      "/api/chat": { target: agente, rewrite: () => "/chat" },
      "/api/salud": { target: agente, rewrite: () => "/salud" },
      "/api/resumen": { target: agente, rewrite: () => "/resumen" },
      "/api/trazas": { target: agente, rewrite: (ruta) => ruta.replace(/^\/api/, "") },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/pruebas/preparar.ts"],
    css: false,
  },
}));
