(venv) PS C:\Users\hitss\Documents\MVP\FluentBridge> python .\main.py
2026-06-16 20:50:59 | INFO     | audio_engine:_find_devices:73 - Escaneando dispositivos de audio por defecto...
2026-06-16 20:50:59 | INFO     | audio_engine:_find_devices:79 - Seleccionado dispositivo de entrada por defecto: [0] Mapeador de som da Microsoft - Input
2026-06-16 20:50:59 | WARNING  | audio_engine:_find_devices:91 - No se encontró 'CABLE Input'. Usando primer dispositivo de salida.
2026-06-16 20:50:59 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 0, Out: 2)
2026-06-16 20:51:00 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:00 | INFO     | gcp_pipeline:run_pipeline:117 - Iniciando pipeline de GCP (es-ES -> en-US)
2026-06-16 20:51:00 | INFO     | gcp_pipeline:run_pipeline:144 - Estableciendo conexión con Google Media Translation...
2026-06-16 20:51:00 | SUCCESS  | __main__:start:169 - Servidor WebSocket iniciado en ws://127.0.0.1:8888
2026-06-16 20:51:00 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:02 | INFO     | __main__:handle_client:84 - Nuevo cliente conectado. Total: 1
2026-06-16 20:51:10 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:14 | INFO     | audio_engine:set_devices:180 - Configuración de dispositivos actualizada: In=1, Out=2
2026-06-16 20:51:14 | INFO     | audio_engine:stop:161 - Deteniendo motor de audio...
2026-06-16 20:51:14 | INFO     | audio_engine:stop:174 - Motor de audio detenido.
2026-06-16 20:51:14 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 1, Out: 2)
2026-06-16 20:51:14 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:14 | INFO     | gcp_pipeline:update_config:55 - Pipeline actualizado: es-ES -> en-US (Out: 2)
2026-06-16 20:51:14 | SUCCESS  | __main__:handle_client:117 - Configuración actualizada y aplicada.
2026-06-16 20:51:15 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:17 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:19 | INFO     | audio_engine:set_devices:180 - Configuración de dispositivos actualizada: In=1, Out=3
2026-06-16 20:51:19 | INFO     | audio_engine:stop:161 - Deteniendo motor de audio...
2026-06-16 20:51:19 | INFO     | audio_engine:stop:174 - Motor de audio detenido.
2026-06-16 20:51:19 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 1, Out: 3)
2026-06-16 20:51:19 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:19 | INFO     | gcp_pipeline:update_config:55 - Pipeline actualizado: es-ES -> en-US (Out: 3)
2026-06-16 20:51:19 | SUCCESS  | __main__:handle_client:117 - Configuración actualizada y aplicada.
2026-06-16 20:51:20 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:22 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:24 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:25 | INFO     | audio_engine:set_devices:180 - Configuración de dispositivos actualizada: In=0, Out=3
2026-06-16 20:51:25 | INFO     | audio_engine:stop:161 - Deteniendo motor de audio...
2026-06-16 20:51:25 | INFO     | audio_engine:stop:174 - Motor de audio detenido.
2026-06-16 20:51:25 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 0, Out: 3)
2026-06-16 20:51:26 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:26 | INFO     | gcp_pipeline:update_config:55 - Pipeline actualizado: es-ES -> en-US (Out: 3)
2026-06-16 20:51:26 | SUCCESS  | __main__:handle_client:117 - Configuración actualizada y aplicada.
2026-06-16 20:51:27 | INFO     | __main__:handle_client:121 - Mute activado (Captura detenida)
2026-06-16 20:51:30 | INFO     | audio_engine:set_devices:180 - Configuración de dispositivos actualizada: In=1, Out=3
2026-06-16 20:51:30 | INFO     | audio_engine:stop:161 - Deteniendo motor de audio...
2026-06-16 20:51:30 | INFO     | audio_engine:stop:174 - Motor de audio detenido.
2026-06-16 20:51:30 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 1, Out: 3)
2026-06-16 20:51:30 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:30 | INFO     | gcp_pipeline:update_config:55 - Pipeline actualizado: es-ES -> en-US (Out: 3)
2026-06-16 20:51:30 | SUCCESS  | __main__:handle_client:117 - Configuración actualizada y aplicada.
2026-06-16 20:51:32 | INFO     | audio_engine:set_devices:180 - Configuración de dispositivos actualizada: In=1, Out=2
2026-06-16 20:51:32 | INFO     | audio_engine:stop:161 - Deteniendo motor de audio...
2026-06-16 20:51:32 | INFO     | audio_engine:stop:174 - Motor de audio detenido.
2026-06-16 20:51:32 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 1, Out: 2)
2026-06-16 20:51:33 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:33 | INFO     | gcp_pipeline:update_config:55 - Pipeline actualizado: es-ES -> en-US (Out: 2)
2026-06-16 20:51:33 | SUCCESS  | __main__:handle_client:117 - Configuración actualizada y aplicada.
2026-06-16 20:51:34 | INFO     | audio_engine:set_devices:180 - Configuración de dispositivos actualizada: In=0, Out=2
2026-06-16 20:51:34 | INFO     | audio_engine:stop:161 - Deteniendo motor de audio...
2026-06-16 20:51:34 | INFO     | audio_engine:stop:174 - Motor de audio detenido.
2026-06-16 20:51:34 | INFO     | audio_engine:start:136 - Iniciando captura de audio (In: 0, Out: 2)
2026-06-16 20:51:34 | INFO     | audio_engine:start:151 - Motor de audio en marcha.
2026-06-16 20:51:34 | INFO     | gcp_pipeline:update_config:55 - Pipeline actualizado: es-ES -> en-US (Out: 2)
2026-06-16 20:51:34 | SUCCESS  | __main__:handle_client:117 - Configuración actualizada y aplicada.
2026-06-16 20:51:38 | INFO     | __main__:handle_client:126 - Mute desactivado (Captura reactivada)
2026-06-16 20:51:38 | INFO     | audio_engine:_audio_callback:118 - Capturando voz...
2026-06-16 20:51:40 | INFO     | __main__:handle_client:133 - Cliente desconectado. Total: 0