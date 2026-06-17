import asyncio
import json
import socket
import sys
import time
from loguru import logger
import websockets
from audio_engine import AudioEngine
from gcp_pipeline import GCPPipeline
from typing import Set

class FluentBridgeApp:
    def __init__(self, host: str = "127.0.0.1", port: int = 8888):
        self.host = host
        self.port = port
        self.audio_engine = AudioEngine()
        self.pipeline = GCPPipeline(
            audio_queue=self.audio_engine.input_queue,
            output_device_index=self.audio_engine.output_device_index,
            on_translation=self._handle_translation,
            audio_chunk_bytes=self.audio_engine.chunk_size * 2,
        )
        
        self.clients: Set[websockets.WebSocketServerProtocol] = set()
        self.recent_logs = []
        self.last_heartbeat = time.time()
        
        # Configurar loguru para enviar logs a los clientes WS
        logger.add(self._ws_log_sink, level="INFO")

    def _handle_translation(self, translation_data: dict):
        """Callback invocado por el pipeline cuando hay una traducción."""
        msg = {
            "type": "translation",
            "data": translation_data
        }
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._broadcast(msg))
        except RuntimeError:
            pass

    def _ws_log_sink(self, message):
        """Envía logs procesados a los clientes conectados."""
        msg = {
            "type": "log",
            "data": message.record["message"],
            "level": message.record["level"].name
        }

        self.recent_logs.append(msg)
        self.recent_logs = self.recent_logs[-50:]

        if not self.clients:
            return
            
        try:
            loop = asyncio.get_running_loop()
            if loop.is_closed():
                return
        except RuntimeError:
            return

        loop.create_task(self._broadcast(msg))

    async def _broadcast(self, message: dict):
        """Envía un mensaje JSON a todos los clientes conectados."""
        if not self.clients:
            return
        payload = json.dumps(message)
        # En websockets v14+, se usa .state para verificar si está OPEN
        # O simplemente se intenta enviar y se maneja la excepción
        active_clients = []
        for client in list(self.clients):
            try:
                if hasattr(client, "state"):
                    from websockets.protocol import State
                    if client.state is State.OPEN:
                        active_clients.append(client)
                elif getattr(client, "open", True): # Fallback para versiones antiguas
                    active_clients.append(client)
            except Exception:
                continue

        if active_clients:
            await asyncio.gather(*[client.send(payload) for client in active_clients], return_exceptions=True)

    async def handle_client(self, websocket):
        """Maneja la conexión de un nuevo cliente WebSocket."""
        self.clients.add(websocket)
        for log_msg in self.recent_logs[-20:]:
            await websocket.send(json.dumps(log_msg))
        logger.info(f"Nuevo cliente conectado. Total: {len(self.clients)}")
        try:
            async for message in websocket:
                data = json.loads(message)
                action = data.get("action")
                
                if action == "ping":
                    self.last_heartbeat = time.time()
                    await websocket.send(json.dumps({"action": "pong"}))
                
                elif action == "get_devices":
                    devices = self.audio_engine.get_devices()
                    await websocket.send(json.dumps({
                        "type": "devices",
                        "data": devices
                    }))

                elif action == "get_voices":
                    language_code = data.get("language_code")
                    voices = await self.pipeline.list_tts_voices(language_code=language_code)
                    await websocket.send(json.dumps({
                        "type": "voices",
                        "data": voices,
                        "language_code": language_code or self.pipeline.target_lang,
                    }))
                 
                elif action == "update_config":
                    config = data.get("config", {})
                    # Actualizar Engine
                    in_idx = config.get("input_device")
                    out_idx = config.get("output_device")
                    if in_idx is not None and out_idx is not None:
                        input_changed = in_idx != self.audio_engine.input_device_index
                        output_changed = out_idx != self.audio_engine.output_device_index

                        if input_changed or output_changed:
                            self.audio_engine.set_devices(in_idx, out_idx)

                        # Solo reiniciar captura si cambió el dispositivo de entrada.
                        if input_changed:
                            await self.audio_engine.start()
                    
                    # Actualizar Pipeline
                    self.pipeline.update_config(
                        source_lang=config.get("source_lang"),
                        target_lang=config.get("target_lang"),
                        output_index=out_idx,
                        tts_voice_name=config.get("tts_voice_name"),
                    )
                    logger.success("Configuración actualizada y aplicada.")

                elif action == "mute":
                    self.audio_engine.is_muted = True
                    logger.info("Mute activado (Captura detenida)")
                    await self._broadcast({"type": "status", "muted": True})
                    
                elif action == "unmute":
                    self.audio_engine.is_muted = False
                    logger.info("Mute desactivado (Captura reactivada)")
                    await self._broadcast({"type": "status", "muted": False})
                    
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            self.clients.remove(websocket)
            logger.info(f"Cliente desconectado. Total: {len(self.clients)}")


    async def monitor_heartbeat(self):
        """Tarea que cierra la app si no se reciben pings del frontend."""
        # Dar un margen de 60 segundos al inicio para que el frontend cargue
        await asyncio.sleep(60)
        while True:
            await asyncio.sleep(5)
            if time.time() - self.last_heartbeat > 20:
                logger.warning("Heartbeat timeout. Electron probablemente se cerró. Apagando...")
                await self.shutdown()
                sys.exit(0)

    async def shutdown(self):
        """Cierre elegante de todos los componentes."""
        logger.info("Iniciando cierre elegante...")
        await self.pipeline.stop()
        await self.audio_engine.stop()
        logger.info("FluentBridge apagado.")

    @staticmethod
    def _is_port_in_use(host: str, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.3)
            return sock.connect_ex((host, port)) == 0

    async def start(self):
        """Inicia el servidor y los componentes de audio/traducción."""
        try:
            if self._is_port_in_use(self.host, self.port):
                raise RuntimeError(
                    f"El puerto {self.host}:{self.port} ya esta en uso. "
                    "Probablemente ya hay otra instancia de FluentBridge abierta desde Electron o desde otra terminal."
                )

            # Sobrescribir el índice de salida una vez escaneado
            await self.audio_engine.start()
            self.pipeline.output_device_index = self.audio_engine.output_device_index
            
            # Iniciar pipeline de GCP en background
            pipeline_task = asyncio.create_task(self.pipeline.run_pipeline())
            
            # Iniciar monitor de heartbeat
            heartbeat_task = asyncio.create_task(self.monitor_heartbeat())
            
            # Iniciar servidor WebSocket
            async with websockets.serve(self.handle_client, self.host, self.port):
                logger.success(f"Servidor WebSocket iniciado en ws://{self.host}:{self.port}")
                await asyncio.Future() # Mantener corriendo
        except Exception as e:
            if not isinstance(e, asyncio.CancelledError):
                logger.error(f"Error en la aplicación: {e}")
            raise
        finally:
            await self.shutdown()

async def _main():
    app = FluentBridgeApp()
    await app.start()

if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"Error fatal: {e}")
