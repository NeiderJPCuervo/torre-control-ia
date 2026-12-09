# ADR 0002: un LLM simulado como proveedor por defecto

- **Estado:** aceptada
- **Fecha:** 2026-12-09

## Contexto

- El equipo de desarrollo tiene 5,6 GB de RAM (unos 2 GB libres). Un modelo local útil ocupa entre 1 y 5 GB y responde lento en CPU.
- Una API de pago cuesta dinero en cada prueba y el generador de tráfico hace cientos de solicitudes.
- El CI de GitHub Actions no tiene GPU ni debe tener llaves de API.

## Decisión

El proveedor por defecto es `simulado`: decide con reglas qué herramienta usar, redacta con plantillas y **se comporta como un LLM para la plataforma**:

- varios pasos (modelo → herramienta → modelo);
- tokens de entrada que crecen con cada paso, porque se reenvía la conversación;
- latencia lognormal con una cola lenta del 2 %, lo que hace interesante el p95;
- precio de referencia igual a `claude-opus-5-5` (`costos.toml`), para practicar FinOps con cifras realistas.

Ollama (modelo local pequeño) y Claude (API real) quedan como proveedores opcionales en la fase 2, detrás de la misma interfaz (`app/proveedores/base.py`).

## Consecuencias

- Las pruebas y el CI son rápidos, deterministas (`SEMILLA`) y gratis.
- Las respuestas no son "inteligentes": el simulador no sirve para evaluar la calidad del lenguaje, solo la plataforma.
- Los dashboards no cambian al pasar a un modelo real, porque todos los proveedores emiten los mismos atributos `gen_ai.*`.
