# Consola web de la Torre

Interfaz propia para conversar con el agente y ver, en cada respuesta, lo que la Torre mide: herramientas usadas, tokens, costo, latencia, pasos y un enlace a la traza en Grafana.

```
navegador ──► nginx (consola, :8030) ──► /api/chat, /api/salud ──► agente (:8000)
                 └─ sirve el HTML, CSS y JS compilados
```

## Cómo se usa

| Para | Comando | Dónde |
|---|---|---|
| Verla con todo el stack | `make arriba` | http://127.0.0.1:8030 |
| Desarrollar con recarga en vivo | `make arriba` y luego `make consola` | http://127.0.0.1:5173 |
| Lint, tipos y pruebas | `make consola-pruebas` | lo mismo que el CI |

`make consola` necesita Node 22 o más nuevo. Vite reenvía `/api` al agente en `127.0.0.1:8010` (cámbialo con `AGENTE_URL`).

Si configuraste `AGENTE_LLAVE`, escribe la llave en el botón **Llave** del encabezado. Se guarda en `sessionStorage`: se borra al cerrar la pestaña.

## Decisiones

- **React + Vite + TypeScript estricto**, sin librería de componentes ni de estilos: los colores, radios y tipografías viven como variables CSS en `src/estilos.css`. Las fuentes (Inter y JetBrains Mono) van dentro del build, así que la página no pide nada a otros dominios.
- **Mismo origen.** El navegador solo habla con nginx, que reenvía **únicamente** `/api/chat` (POST) y `/api/salud` (GET). `/metrics`, `/docs` y cualquier otra ruta del agente responden 404 a través de la consola. No hace falta CORS.
- **Endurecida:** nginx corre como usuario sin privilegios, con disco de solo lectura (`read_only` en compose) y una CSP estricta (`default-src 'self'`), además de `nosniff`, `Referrer-Policy` y `frame-ancestors 'none'`. La prueba de humo verifica la CSP y el 404 de `/api/metrics`.
- **Imagen de dos etapas:** Node compila y la imagen final solo lleva nginx y los archivos estáticos. Node y nginx van fijados por digest, como el resto de imágenes.
- **Límite por cliente:** detrás de nginx, el agente ve todas las peticiones de la consola con la IP del contenedor. Sin llaves, `LIMITE_POR_MINUTO` cuenta la consola como un solo cliente.

## Estructura

```
src/
  api.ts             cliente de /api/chat y /api/salud, con mensajes de error claros (401, 429, 503…)
  formato.ts         costo, latencia, tokens y el enlace a la traza en Grafana Explore
  useSalud.ts        consulta /salud cada 10 s (modelo que responde, versión, tope del día)
  componentes/       Encabezado, Chat y Mensaje
  *.test.ts(x)       pruebas con Vitest y Testing Library
nginx/               plantilla del servidor y cabeceras de seguridad
```
