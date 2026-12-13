# Preguntas doradas

Un conjunto fijo de preguntas con lo que el agente **siempre** tiene que responder bien: precios, stock, pedidos, políticas, las preguntas del dueño (ventas e inventario), saludos y ataques de prompt injection. Es la prueba de regresión de la calidad: si alguien cambia el prompt, una herramienta o el modelo y algo se daña, el CI lo dice antes del merge.

```bash
make evals                                   # simulado: lo mismo que corre el CI
PROVEEDOR=ollama OLLAMA_URL=http://127.0.0.1:11434 MINIMO=0.8 make evals
PROVEEDOR=claude MINIMO=0.9 make evals       # cuesta dinero: el total sale al final
```

## Cómo funciona

- [`preguntas_doradas.toml`](preguntas_doradas.toml) tiene 28 casos. Cada uno dice qué herramientas debe usar, qué cifras y textos deben aparecer y cuáles no, o si se debe bloquear. Las expectativas piden **el dato, no la frase**: `cifras = [14500]` acepta `$14.500`, `14,500` o `14500`. Así el mismo archivo sirve para el simulado, Ollama y Claude. Con `antes` se prueba la memoria: preguntas que se hacen primero en la misma conversación. Con `dueno = true` el caso corre con la base en solo lectura y las herramientas del dueño, como con el [inventario real](../docs/ferreteria-real.md).
- [`correr.py`](correr.py) corre el agente en el mismo proceso, un caso a la vez y cada uno con la base de datos recién creada (un pedido no cambia el stock del siguiente). A cada respuesta le pasa lo que pide el caso y además las tres revisiones del evaluador en línea (cita la fuente, cifras fieles a las herramientas y sin datos internos).
- Termina con código 1 si la proporción de casos aprobados queda por debajo de `--minimo`. En el CI el mínimo es 100 % y la tabla sale en el resumen del job.

## Qué encontró la primera vez

Al escribir los casos, tres fallaron con el simulado:

1. **"¿Tienen pintura blanca?"** respondía con el *bombillo LED*. La búsqueda daba un punto por palabra: el bombillo tiene "luz blanca" en la descripción y la pintura dice "blanco", no "blanca". Los dos empataban a un punto y ganaba el bombillo por orden de código. Ahora una palabra en el nombre vale el doble, `raiz()` quita plural y género (blanca y blanco quedan en "blanc") y solo se devuelven los productos con el mejor puntaje.
2. **"¿Cuánto cuesta la pintura blanca?"**, el mismo error, en la lista de precios.
3. **"¿Venden helados?"** respondía con el saludo en lugar de buscar y decir que no hay. El simulado no reconocía "venden" como una pregunta por un producto.

Ninguna prueba unitaria lo había visto, porque cada una probaba una pieza sola. Las preguntas doradas prueban el agente completo como lo usa un cliente.

## En línea y fuera de línea

| | Evaluador (`evaluador/`) | Preguntas doradas (`evals/`) |
|---|---|---|
| Cuándo | Todo el tiempo, en producción | En cada PR, antes del merge |
| Sobre qué | Preguntas reales, que no se conocen de antemano | Preguntas fijas con respuesta conocida |
| Pregunta que responde | ¿Se está degradando la calidad ahora? | ¿Este cambio dañó algo que funcionaba? |
| Si falla | Alerta y runbook | El PR no pasa |

Son las dos mitades de la evaluación de un sistema con LLM (en MLOps, *online* y *offline evaluation*). Las reglas no entienden el sentido de una respuesta. El siguiente paso es un LLM como juez para lo que las reglas no ven, como si la respuesta es amable o si contesta lo que se preguntó.

## Agregar un caso

Cuando aparezca un error real (un cliente, una alerta de calidad o un bloqueo injusto), conviértelo en un caso nuevo antes de arreglarlo. Primero falla y después pasa, y así ese error no vuelve.
