import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { MODO_DEMO } from "./config";
import { instalarDemo } from "./demo/api-demo";
import "./estilos.css";

// Solo en el build del demo: fetch responde con la grabación. En el build normal,
// MODO_DEMO es false al compilar y el demo ni siquiera entra al paquete.
if (MODO_DEMO) instalarDemo();

const raiz = document.getElementById("raiz");
if (!raiz) throw new Error("Falta el elemento #raiz en index.html");

createRoot(raiz).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
