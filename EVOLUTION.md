# Plan de Evolucion del Proyecto

Objetivo: transformar FluentBridge en una herramienta de traduccion profesional, estable y de alto rendimiento.

## Proposito del MVP

FluentBridge escucha lo que dices en un idioma, lo transcribe, lo traduce al idioma de destino y lo reproduce con una voz natural.

La meta del producto es servir en trabajo real:

- entrevistas y reuniones bilingues
- soporte, ventas y llamadas con clientes
- conversaciones donde necesitas hablar y responder en otro idioma sin escribir

## Estado actual del MVP

- [x] Captura de audio en tiempo real desde microfono o dispositivo seleccionado.
- [x] Transcripcion continua con Google Speech-to-Text.
- [x] Traduccion del texto con Google Translate.
- [x] Reproduccion de la traduccion con Google Text-to-Speech.
- [x] Selector de voz filtrado a familias estables: `Standard`, `Neural2`, `Wavenet`.
- [x] Reinicio automatico del stream cuando cambia el idioma de origen.
- [x] Cache de traducciones y menor frecuencia en parciales para reducir consumo de GCP.
- [x] Cambios de voz o salida sin reiniciar innecesariamente la captura de audio.

## Fase 1: Estabilidad y Cimientos

- [x] Refactorizacion asincrona completa con `asyncio`.
- [x] Manejo robusto de errores de conexion y reconexion automatica.
- [x] Sistema de logs estructurado con Loguru.
- [x] Integracion estable de WebSockets con el frontend.
- [x] Correccion del puente PyAudio -> `asyncio.Queue` para que el audio llegue al pipeline real.

## Fase 2: Rendimiento y Calidad de Audio

- [ ] Optimizar el VAD para evitar cortes en frases largas.
- [ ] Implementar buffering circular para no perder el inicio de una frase.
- [ ] Agregar control de ganancia si la entrada de audio es demasiado baja.
- [x] Reducir requests parciales repetidos hacia GCP con cooldown y cache.

## Fase 3: Interfaz de Usuario

- [x] Mostrar al usuario lo que el sistema escucho y lo que finalmente tradujo.
- [x] Guardar historial visible de traducciones durante la sesion actual.
- [x] Mejorar el selector de dispositivos y voz para cambios mas claros.
- [ ] Mostrar indicadores claros de estado de Google, ruido de fondo y caida de API.

## Fase 4: Caracteristicas Avanzadas

- [x] Soporte multi idioma sin reiniciar la app completa.
- [ ] Evaluar un modo offline con modelos locales como Faster-Whisper.
- [ ] Cifrar las comunicaciones locales via WebSocket.

---

Este documento es dinamico y debe actualizarse segun el estado real del MVP.
