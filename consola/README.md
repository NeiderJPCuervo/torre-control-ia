# Consola web de la Torre

Interfaz propia de la Torre. En una sola pantalla:

- **Señales doradas** de los últimos 30 minutos con minigráficas: solicitudes/min, tasa de error, latencia p95, calidad e intentos de injection. Los colores siguen los mismos umbrales que Grafana y las alertas.
- **Presupuesto de error** del SLO de 99 % (30 días) y el burn rate de la última hora.
- **Modo guardián:** la escalera de modelos y cuál responde ahora.
- **Gasto:** el del día frente al tope, el de los últimos 30 minutos, el costo por solicitud y la proyección del mes.
- **Chat** con el agente: cada respuesta muestra sus herramientas, tokens, costo, latencia y pasos.
- **Cascada de la traza** de cada respuesta (agente → modelo → herramientas), con un botón para abrirla en Grafana.

```
navegador ──► nginx (consola, :8030) ──► /api/chat, /api/salud ──────────► agente (:8000)
                 │                       /api/resumen, /api/trazas/<id> ──► agente ──► Prometheus, Tempo
                 └─ sirve el HTML, CSS y JS compilados
```

## Cómo se usa

| Para | Comando | Dónde |
|---|---|---|
| Verla con todo el stack | `make arriba` | http://127.0.0.1:8030 |
| Desarrollar con recarga en vivo | `make arriba` y luego `make consola` | http://127.0.0.1:5173 |
| Lint, tipos y pruebas | `make consola-pruebas` | lo mismo que el CI |
| Verla con datos grabados, sin agente ni Docker | `make demo` | http://127.0.0.1:5173 |
| Compilar el demo para GitHub Pages | `npm run build:demo` | `dist-demo/` |

`make consola` necesita Node 22 o más nuevo. Vite reenvía `/api` al agente en `127.0.0.1:8010` (cámbialo con `AGENTE_URL`).

Si configuraste `AGENTE_LLAVE`, escribe la llave en el botón **Llave** del encabezado. Se guarda en `sessionStorage`: se borra al cerrar la pestaña.

## Decisiones

- **React + Vite + TypeScript estricto**, sin librería de componentes ni de estilos: los colores, radios y tipografías viven como variables CSS en `src/estilos.css`. Las fuentes (Inter y JetBrains Mono) van dentro del build, así que la página no pide nada a otros dominios.
- **Mismo origen.** El navegador solo habla con nginx, que reenvía **únicamente** `/api/chat` (POST), `/api/salud`, `/api/resumen` y `/api/trazas/<id>` (GET). `/metrics`, `/docs` y cualquier otra ruta del agente responden 404 a través de la consola. No hace falta CORS.
- **El navegador nunca consulta Prometheus ni Tempo.** El agente hace consultas fijas (`app/resumen.py`, las mismas de los dashboards y las alertas): nadie puede mandar PromQL propio. El resumen se guarda 5 s en caché para que varias pestañas no multipliquen la carga.
- **Sin estilos en línea.** Las barras y minigráficas son SVG con atributos (`width="38%"`) y los colores van por clase. Por eso la CSP puede prohibir `style` en línea.
- **Endurecida:** nginx corre como usuario sin privilegios, con disco de solo lectura (`read_only` en compose) y una CSP estricta (`default-src 'self'`), además de `nosniff`, `Referrer-Policy` y `frame-ancestors 'none'`. La prueba de humo verifica la CSP y el 404 de `/api/metrics`.
- **Imagen de dos etapas:** Node compila y la imagen final solo lleva nginx y los archivos estáticos. Node y nginx van fijados por digest, como el resto de imágenes.
- **Límite por cliente:** detrás de nginx, el agente ve todas las peticiones de la consola con la IP del contenedor. Sin llaves, `LIMITE_POR_MINUTO` cuenta la consola como un solo cliente.

## Estructura

```
src/
  api.ts             cliente de /api/chat, /salud, /resumen y /trazas, con mensajes de error claros (401, 429, 503…)
  formato.ts         costo, latencia, tokens y el enlace a la traza en Grafana Explore
  useSondeo.ts       consulta /salud y /resumen cada 10 s (lo que tarda en exportarse la telemetría)
  componentes/       Encabezado, Kpis, Paneles (presupuesto, guardián, gasto), Chat, Mensaje y Cascada
  demo/              modo demo: fetch con datos grabados (grabacion.json), aviso y capturas de Grafana (docs/demo.md)
  *.test.ts(x)       pruebas con Vitest y Testing Library
nginx/               plantilla del servidor y cabeceras de seguridad
```
