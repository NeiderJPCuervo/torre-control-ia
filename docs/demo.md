# Modo demo: la consola en GitHub Pages

Para un portafolio, pedirle a alguien que instale Docker y corra `make arriba` es demasiado. El modo demo es la misma consola web compilada con datos **grabados** de un simulacro real. Es una página estática: no tiene servidor, no gasta en la API y se puede publicar gratis.

## Qué muestra

- **Chat:** las preguntas grabadas aparecen como sugerencias. Cada respuesta trae su telemetría real (herramientas, tokens, costo y latencia) y la cascada de su traza. Entre ellas hay dos ataques de prompt injection bloqueados. Una pregunta que no está grabada recibe un aviso que invita a correr la Torre en vivo.
- **Paneles:** las fotos de `/resumen` se repiten en bucle, una cada 10 s. Así se ven el tráfico normal, la falla de `make caos`, la recuperación de `make calma` y el error budget que se gasta.
- **Grafana:** como el demo no tiene Grafana, muestra las capturas de `docs/img/` de los tres dashboards.
- Un aviso arriba explica que es una grabación, con la fecha y el enlace al código.

## Cómo funciona

`npm run build:demo` compila con `--mode demo` (variable `VITE_DEMO=1`, en `consola/.env.demo`). En ese modo, `main.tsx` cambia `fetch` por `crearFetchDemo()` (`consola/src/demo/api-demo.ts`). Esa función responde `/api/chat`, `/api/salud`, `/api/resumen` y `/api/trazas/{id}` con lo que hay en `consola/src/demo/grabacion.json`. El resto de la consola no cambia: no sabe que es un demo.

En el build normal (`npm run build`, la imagen de nginx), `MODO_DEMO` es `false` al compilar, así que el código y los datos del demo no entran al paquete. El CI compila los dos modos, y una prueba verifica que la grabación tenga todas las sugerencias, una traza por respuesta y los paneles.

`--base ./` deja todas las rutas relativas. Por eso el mismo `dist-demo/` sirve en `usuario.github.io/torre-control-ia/`, en un dominio propio o en cualquier hosting estático.

## Volver a grabar

Con el stack arriba, el tráfico y el simulacro en otras terminales:

```bash
make arriba
SEGUNDOS=1500 make trafico     # terminal 2: 25 min de carga
make ataque                    # terminal 3, al rato: intentos de injection para los paneles
make grabar-demo               # terminal 4: unos 15 min (10 preguntas y 40 fotos, una cada 20 s)
make caos                      # unos 5 min después de empezar a grabar
make calma                     # 4 min después
```

El script escribe `consola/src/demo/grabacion.json` (unos 200 KB). Revisa el demo con `make demo` (http://127.0.0.1:5173) antes de hacer commit. Para cambiar las preguntas, edita `PREGUNTAS` en `scripts/grabar_demo.py`. Las cuatro primeras tienen que ser las sugerencias de la consola (`consola/src/sugerencias.ts`).

## Publicar en GitHub Pages

El workflow `.github/workflows/demo.yml` compila y publica en cada push a `main` que toque `consola/` o `docs/img/`. También se puede lanzar a mano desde *Actions → Demo en GitHub Pages → Run workflow*. Solo corre si la variable `PUBLICAR_DEMO` vale `true`, para no fallar mientras Pages esté apagado.

Lo que tienes que hacer tú, una sola vez:

1. **Que Pages esté disponible.** Con GitHub Free, Pages solo publica desde repositorios **públicos**. Desde un repositorio privado necesitas GitHub Pro, que viene gratis en el [GitHub Student Developer Pack](https://education.github.com/pack). Revisa [los límites actuales](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits): cambian. Ojo: aunque el repositorio sea privado, la página publicada es pública.
2. *Settings → Pages → Build and deployment → Source:* **GitHub Actions**.
3. *Settings → Secrets and variables → Actions → Variables → New repository variable:* `PUBLICAR_DEMO` = `true`.
4. *Actions → Demo en GitHub Pages → Run workflow.* Al terminar, el job "Publicar en GitHub Pages" muestra la URL, del estilo `https://<usuario>.github.io/torre-control-ia/`.

El job que publica es el único con permisos de escritura sobre Pages (`pages: write` e `id-token: write`). El que compila solo lee el repositorio.

## Seguridad

- El demo no tiene llaves, endpoints ni datos personales: solo respuestas del proveedor simulado sobre el catálogo de ejemplo.
- `grabar_demo.py` graba lo que devuelve la API, sin cambios. Si algún día grabas con un modelo de pago, revisa el JSON antes de publicarlo.
- GitHub Pages no permite poner cabeceras como la CSP de nginx. El demo no habla con ningún servidor, así que no le hacen falta.
