import asyncio
import pyaudio
import webrtcvad
import sys
import time
from loguru import logger
from typing import Optional

# Configuracion de logging estructurado
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
)


class AudioEngine:
    """
    Motor de captura de audio con VAD.

    El stream hacia Google debe mantenerse continuo. Por eso, cuando no se
    detecta voz por un pequeno margen, el motor encola silencio para sostener
    la sesion sin seguir enviando audio real de ambiente indefinidamente.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_duration_ms: int = 30,
        vad_aggressiveness: int = 2,
        trailing_silence_ms: int = 900,
    ):
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.chunk_size = int(sample_rate * frame_duration_ms / 1000)
        self.trailing_silence_ms = trailing_silence_ms
        self.trailing_silence_frames = max(1, trailing_silence_ms // frame_duration_ms)

        self.pa = pyaudio.PyAudio()
        self.vad = webrtcvad.Vad(vad_aggressiveness)
        self.silence_frame = b"\x00" * (self.chunk_size * 2)

        self.input_queue: asyncio.Queue = asyncio.Queue()
        self.input_stream: Optional[pyaudio.Stream] = None

        self.input_device_index: Optional[int] = None
        self.output_device_index: Optional[int] = None

        self.is_running = False
        self.is_muted = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._speech_hold_frames = 0

    def get_devices(self):
        """Devuelve una lista de dispositivos de entrada y salida disponibles."""
        devices = {"input": [], "output": []}
        info = self.pa.get_host_api_info_by_index(0)
        num_devices = info.get("deviceCount", 0)

        for i in range(num_devices):
            device_info = self.pa.get_device_info_by_index(i)
            device = {
                "index": i,
                "name": device_info.get("name"),
                "channels": {
                    "in": device_info.get("maxInputChannels"),
                    "out": device_info.get("maxOutputChannels"),
                },
            }
            if device["channels"]["in"] > 0:
                devices["input"].append(device)
            if device["channels"]["out"] > 0:
                devices["output"].append(device)
        return devices

    def _find_devices(self) -> None:
        """Busca dinamicamente los dispositivos por defecto si no estan configurados."""
        if self.input_device_index is not None and self.output_device_index is not None:
            return

        logger.info("Escaneando dispositivos de audio por defecto...")
        devices = self.get_devices()

        if self.input_device_index is None and devices["input"]:
            preferred_input = next(
                (device for device in devices["input"] if "Mapeador de som da Microsoft" not in device["name"]),
                devices["input"][0],
            )
            self.input_device_index = preferred_input["index"]
            logger.info(
                f"Seleccionado dispositivo de entrada por defecto: [{self.input_device_index}] {preferred_input['name']}"
            )

        if self.output_device_index is None:
            for device in devices["output"]:
                if "CABLE Input" in device["name"]:
                    self.output_device_index = device["index"]
                    logger.info(
                        f"Seleccionado dispositivo de salida virtual: [{device['index']}] {device['name']}"
                    )
                    break

            if self.output_device_index is None and devices["output"]:
                preferred_output = next(
                    (device for device in devices["output"] if "Mapeador de som da Microsoft" not in device["name"]),
                    devices["output"][0],
                )
                self.output_device_index = preferred_output["index"]
                logger.warning(f"No se encontro 'CABLE Input'. Usando salida por defecto: {preferred_output['name']}")

    def _audio_callback(self, in_data, frame_count, time_info, status):
        """Callback de PyAudio para captura no bloqueante."""
        if status:
            logger.warning(f"Estado de stream de audio: {status}")

        if self.is_muted:
            return (None, pyaudio.paContinue)

        try:
            is_speech = self.vad.is_speech(in_data, self.sample_rate)

            if is_speech:
                self._speech_hold_frames = self.trailing_silence_frames
                payload = in_data
            elif self._speech_hold_frames > 0:
                self._speech_hold_frames -= 1
                payload = in_data
            else:
                payload = self.silence_frame

            if not self._loop or self._loop.is_closed() or not self._loop.is_running():
                if getattr(self, "_last_loop_warning", 0) + 2 < time.time():
                    logger.warning("Loop de asyncio no disponible; audio descartado.")
                    self._last_loop_warning = time.time()
                return (None, pyaudio.paContinue)

            self._loop.call_soon_threadsafe(self.input_queue.put_nowait, payload)

            if is_speech and getattr(self, "_last_speech_log", 0) + 2 < time.time():
                logger.info("Capturando voz...")
                self._last_speech_log = time.time()

        except Exception as e:
            logger.error(f"Error en callback de audio: {e}")

        return (None, pyaudio.paContinue)

    async def start(self):
        """Inicia la captura de audio."""
        if self.is_running:
            await self.stop()

        self._find_devices()
        self._loop = asyncio.get_running_loop()
        self._speech_hold_frames = 0

        logger.info(f"Iniciando captura de audio (In: {self.input_device_index}, Out: {self.output_device_index})")

        try:
            self.input_stream = self.pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self.sample_rate,
                input=True,
                input_device_index=self.input_device_index,
                frames_per_buffer=self.chunk_size,
                stream_callback=self._audio_callback,
            )

            self.input_stream.start_stream()
            self.is_running = True
            logger.info("Motor de audio en marcha.")
        except Exception as e:
            logger.error(f"Fallo al abrir stream de audio: {e}")
            self.is_running = False

    async def stop(self):
        """Detiene la captura y libera recursos."""
        if not self.is_running:
            return

        logger.info("Deteniendo motor de audio...")
        self.is_running = False

        if self.input_stream:
            try:
                self.input_stream.stop_stream()
                self.input_stream.close()
            except Exception:
                pass
            self.input_stream = None

        self._loop = None
        self._speech_hold_frames = 0
        logger.info("Motor de audio detenido.")

    def set_devices(self, input_index: int, output_index: int):
        """Actualiza los indices de dispositivos."""
        self.input_device_index = input_index
        self.output_device_index = output_index
        logger.info(f"Configuracion de dispositivos actualizada: In={input_index}, Out={output_index}")

    async def get_audio_chunk(self) -> bytes:
        """Obtiene el siguiente chunk de audio de la cola."""
        return await self.input_queue.get()


if __name__ == "__main__":
    async def main():
        engine = AudioEngine()
        try:
            await engine.start()
            logger.info("Capturando 5 segundos de audio...")

            count = 0
            while count < 100:
                await engine.get_audio_chunk()
                count += 1
                if count % 10 == 0:
                    logger.info(f"Procesados {count} chunks...")

        except KeyboardInterrupt:
            pass
        except Exception as e:
            logger.exception(f"Error durante la prueba: {e}")
        finally:
            await engine.stop()

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
