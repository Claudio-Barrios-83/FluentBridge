import asyncio
import json
import socket
import sys
import time
from typing import Dict, Optional, Set

import websockets
from loguru import logger

from audio_engine import AudioEngine
from gcp_pipeline import GCPPipeline


class FluentBridgeApp:
    def __init__(self, host: str = "127.0.0.1", port: int = 8888):
        self.host = host
        self.port = port

        self.audio_engine = AudioEngine()
        self.config = {
            **self.audio_engine.get_default_config(),
            "your_language": "es-ES",
            "their_language": "en-US",
            "send_voice_name": "",
            "monitor_voice_name": "",
        }

        self.pipelines = {
            "outbound": GCPPipeline(
                audio_queue=self.audio_engine.get_channel_queue("local"),
                source_lang=self.config["your_language"],
                target_lang=self.config["their_language"],
                output_device_index=self.config["send_output_device"],
                tts_voice_name=self.config["send_voice_name"],
                on_translation=self._handle_translation,
                audio_chunk_bytes=self.audio_engine.chunk_size * 2,
                route_id="outbound",
                route_label="You -> Them",
            ),
            "inbound": GCPPipeline(
                audio_queue=self.audio_engine.get_channel_queue("remote"),
                source_lang=self.config["their_language"],
                target_lang=self.config["your_language"],
                output_device_index=self.config["monitor_output_device"],
                tts_voice_name=self.config["monitor_voice_name"],
                on_translation=self._handle_translation,
                audio_chunk_bytes=self.audio_engine.chunk_size * 2,
                route_id="inbound",
                route_label="Them -> You",
            ),
        }
        self.pipeline_tasks: Dict[str, asyncio.Task] = {}

        self.clients: Set[websockets.WebSocketServerProtocol] = set()
        self.recent_logs = []
        self.last_heartbeat = time.time()

        logger.add(self._ws_log_sink, level="INFO")

    def _handle_translation(self, translation_data: dict):
        msg = {"type": "translation", "data": translation_data}
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._broadcast(msg))
        except RuntimeError:
            pass

    def _ws_log_sink(self, message):
        msg = {
            "type": "log",
            "data": message.record["message"],
            "level": message.record["level"].name,
        }

        self.recent_logs.append(msg)
        self.recent_logs = self.recent_logs[-60:]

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
        if not self.clients:
            return

        payload = json.dumps(message)
        active_clients = []
        for client in list(self.clients):
            try:
                if hasattr(client, "state"):
                    from websockets.protocol import State

                    if client.state is State.OPEN:
                        active_clients.append(client)
                elif getattr(client, "open", True):
                    active_clients.append(client)
            except Exception:
                continue

        if active_clients:
            await asyncio.gather(*[client.send(payload) for client in active_clients], return_exceptions=True)

    def _device_lookup(self, devices):
        lookup = {}
        for device in devices["input"] + devices["output"]:
            lookup[device["index"]] = device
        return lookup

    def _route_status(self, route_id: str, devices):
        lookup = self._device_lookup(devices)
        if route_id == "outbound":
            capture_index = self.config["your_input_device"]
            output_index = self.config["send_output_device"]
            source_lang = self.config["your_language"]
            target_lang = self.config["their_language"]
            voice_name = self.config["send_voice_name"]
            label = "You -> Them"
        else:
            capture_index = self.config["remote_input_device"]
            output_index = self.config["monitor_output_device"]
            source_lang = self.config["their_language"]
            target_lang = self.config["your_language"]
            voice_name = self.config["monitor_voice_name"]
            label = "Them -> You"

        task = self.pipeline_tasks.get(route_id)
        return {
            "id": route_id,
            "label": label,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "capture_device": capture_index,
            "capture_device_name": lookup.get(capture_index, {}).get("name"),
            "output_device": output_index,
            "output_device_name": lookup.get(output_index, {}).get("name"),
            "voice_name": voice_name or None,
            "running": bool(task and not task.done()),
        }

    def _build_diagnostics(self, devices):
        diagnostics = list(devices.get("diagnostics", []))
        lookup = self._device_lookup(devices)

        if (
            self.config["your_input_device"] is not None
            and self.config["your_input_device"] == self.config["remote_input_device"]
        ):
            diagnostics.append(
                {
                    "level": "warning",
                    "message": (
                        "Your voice and remote voice are using the same input device. "
                        "Meeting mode works best with a separate loopback capture for remote audio."
                    ),
                }
            )

        if (
            self.config["send_output_device"] is not None
            and self.config["send_output_device"] == self.config["monitor_output_device"]
        ):
            diagnostics.append(
                {
                    "level": "warning",
                    "message": (
                        "The call send output and your monitor output are the same device. "
                        "This increases the risk of echo and feedback."
                    ),
                }
            )

        send_output = lookup.get(self.config["send_output_device"])
        if send_output and "virtual_output" not in send_output.get("roles", []):
            diagnostics.append(
                {
                    "level": "warning",
                    "message": (
                        "The selected call output is not a virtual cable. "
                        "The other participant may not hear the translated voice unless the meeting app uses that device."
                    ),
                }
            )

        if self.audio_engine.is_muted:
            diagnostics.append(
                {
                    "level": "info",
                    "message": "Listening is currently paused.",
                }
            )

        return diagnostics

    def _build_state_payload(self):
        devices = self.audio_engine.get_devices()
        self.config["muted"] = self.audio_engine.is_muted

        return {
            "config": self.config,
            "devices": devices,
            "routes": [
                self._route_status("outbound", devices),
                self._route_status("inbound", devices),
            ],
            "diagnostics": self._build_diagnostics(devices),
            "audio_engine": self.audio_engine.snapshot(),
        }

    def _state_message(self):
        return {"type": "state", "data": self._build_state_payload()}

    def _normalize_optional_int(self, value) -> Optional[int]:
        if value in (None, "", "null"):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _pipeline_should_run(self, route_id: str) -> bool:
        if route_id == "outbound":
            return self.config["your_input_device"] is not None
        return self.config["remote_input_device"] is not None

    def _apply_pipeline_config(self):
        self.pipelines["outbound"].update_config(
            source_lang=self.config["your_language"],
            target_lang=self.config["their_language"],
            output_index=self.config["send_output_device"],
            tts_voice_name=self.config["send_voice_name"],
        )
        self.pipelines["inbound"].update_config(
            source_lang=self.config["their_language"],
            target_lang=self.config["your_language"],
            output_index=self.config["monitor_output_device"],
            tts_voice_name=self.config["monitor_voice_name"],
        )

    def _register_pipeline_task(self, route_id: str, task: asyncio.Task) -> None:
        self.pipeline_tasks[route_id] = task

        def _done_callback(done_task: asyncio.Task, active_route_id: str = route_id):
            current_task = self.pipeline_tasks.get(active_route_id)
            if current_task is done_task:
                self.pipeline_tasks.pop(active_route_id, None)

            try:
                exception = done_task.exception()
            except asyncio.CancelledError:
                logger.info(f"Pipeline {active_route_id} cancelado.")
                return

            if exception:
                logger.error(f"Pipeline {active_route_id} finalizo con error: {exception}")
            else:
                logger.info(f"Pipeline {active_route_id} finalizo.")

        task.add_done_callback(_done_callback)

    async def _start_pipeline(self, route_id: str):
        task = self.pipeline_tasks.get(route_id)
        if task and not task.done():
            return

        pipeline = self.pipelines[route_id]
        task = asyncio.create_task(pipeline.run_pipeline(), name=f"pipeline-{route_id}")
        self._register_pipeline_task(route_id, task)
        logger.info(f"Pipeline {route_id} iniciado.")

    async def _stop_pipeline(self, route_id: str):
        pipeline = self.pipelines[route_id]
        task = self.pipeline_tasks.get(route_id)
        await pipeline.stop()

        if task and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=2)
            except asyncio.TimeoutError:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        self.pipeline_tasks.pop(route_id, None)

    async def _sync_pipelines(self):
        for route_id in ("outbound", "inbound"):
            if self._pipeline_should_run(route_id):
                await self._start_pipeline(route_id)
            else:
                await self._stop_pipeline(route_id)

    async def _apply_config(self, config: dict):
        updates = {}
        for key in (
            "your_input_device",
            "remote_input_device",
            "send_output_device",
            "monitor_output_device",
        ):
            if key in config:
                updates[key] = self._normalize_optional_int(config.get(key))

        for key in ("your_language", "their_language", "send_voice_name", "monitor_voice_name"):
            if key in config:
                updates[key] = config.get(key) or ""

        self.config.update(updates)

        await self.audio_engine.apply_config(
            your_input_device=self.config["your_input_device"],
            remote_input_device=self.config["remote_input_device"],
        )

        self._apply_pipeline_config()
        await self._sync_pipelines()

    async def handle_client(self, websocket):
        self.clients.add(websocket)
        for log_msg in self.recent_logs[-20:]:
            await websocket.send(json.dumps(log_msg))

        await websocket.send(json.dumps(self._state_message()))
        logger.info(f"Nuevo cliente conectado. Total: {len(self.clients)}")

        try:
            async for message in websocket:
                data = json.loads(message)
                action = data.get("action")

                if action == "ping":
                    self.last_heartbeat = time.time()
                    await websocket.send(json.dumps({"action": "pong"}))

                elif action in {"get_state", "get_devices"}:
                    await websocket.send(json.dumps(self._state_message()))

                elif action == "get_voices":
                    language_code = data.get("language_code")
                    request_tag = data.get("request_tag")
                    voices = await self.pipelines["outbound"].list_tts_voices(language_code=language_code)
                    await websocket.send(
                        json.dumps(
                            {
                                "type": "voices",
                                "data": voices,
                                "language_code": language_code,
                                "request_tag": request_tag,
                            }
                        )
                    )

                elif action == "update_config":
                    await self._apply_config(data.get("config", {}))
                    logger.success("Configuracion de meeting mode actualizada y aplicada.")
                    await self._broadcast(self._state_message())

                elif action == "mute":
                    self.audio_engine.set_muted(True)
                    logger.info("Mute activado (Captura detenida)")
                    await self._broadcast({"type": "status", "muted": True})
                    await self._broadcast(self._state_message())

                elif action == "unmute":
                    self.audio_engine.set_muted(False)
                    logger.info("Mute desactivado (Captura reactivada)")
                    await self._broadcast({"type": "status", "muted": False})
                    await self._broadcast(self._state_message())

        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            self.clients.discard(websocket)
            logger.info(f"Cliente desconectado. Total: {len(self.clients)}")

    async def monitor_heartbeat(self):
        await asyncio.sleep(60)
        while True:
            await asyncio.sleep(5)
            if time.time() - self.last_heartbeat > 20:
                logger.warning("Heartbeat timeout. Electron probablemente se cerro. Apagando...")
                await self.shutdown()
                sys.exit(0)

    async def shutdown(self):
        logger.info("Iniciando cierre elegante...")
        for route_id in ("outbound", "inbound"):
            await self._stop_pipeline(route_id)
        await self.audio_engine.stop()
        logger.info("FluentBridge apagado.")

    @staticmethod
    def _is_port_in_use(host: str, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.3)
            return sock.connect_ex((host, port)) == 0

    async def start(self):
        try:
            if self._is_port_in_use(self.host, self.port):
                raise RuntimeError(
                    f"El puerto {self.host}:{self.port} ya esta en uso. "
                    "Probablemente ya hay otra instancia de FluentBridge abierta desde Electron o desde otra terminal."
                )

            await self.audio_engine.start(
                your_input_device=self.config["your_input_device"],
                remote_input_device=self.config["remote_input_device"],
            )
            self._apply_pipeline_config()
            await self._sync_pipelines()

            asyncio.create_task(self.monitor_heartbeat())

            async with websockets.serve(self.handle_client, self.host, self.port):
                logger.success(f"Servidor WebSocket iniciado en ws://{self.host}:{self.port}")
                await asyncio.Future()
        except Exception as exc:
            if not isinstance(exc, asyncio.CancelledError):
                logger.error(f"Error en la aplicacion: {exc}")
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
    except Exception as exc:
        print(f"Error fatal: {exc}")
