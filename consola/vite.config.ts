/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// En desarrollo (npm run dev) Vite reenvía /api al agente, igual que nginx en el
// contenedor: el navegador siempre habla con el mismo origen y no hace falta CORS.
const agente = process.env.AGENTE_URL ?? "http://127.0.0.1:8010";

export default defineConfig({
  plugins: [react()],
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
});
