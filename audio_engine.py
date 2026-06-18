import asyncio
import sys
import time
import unicodedata
from typing import Dict, Optional

import pyaudio
import webrtcvad
from loguru import logger


logger.remove()
logger.add(
    sys.stderr,
    format=(
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>"
    ),
)


LOOPBACK_INPUT_HINTS = (
    "stereo mix",
    "mixagem estereo",
    "mezcla estereo",
    "what u hear",
    "cable output",
    "loopback",
    "monitor of",
    "listen to this device",
    "saida de cabo",
    "soundflower",
    "blackhole",
)

VIRTUAL_OUTPUT_HINTS = (
    "cable input",
    "voicemeeter input",
    "virtual cable",
    "line 1",
    "line 2",
)

MICROPHONE_HINTS = (
    "mic",
    "microphone",
    "microfone",
    "headset",
    "input",
)

MONITOR_OUTPUT_HINTS = (
    "speaker",
    "altofal",
    "headphone",
    "fone",
    "earphone",
    "realtek",
)

GENERIC_EXCLUDE_HINTS = (
    "mapeador de som da microsoft",
    "microsoft sound mapper",
)


class AudioInputChannel:
    """Single capture lane with its own VAD, queue, and device binding."""

    def __init__(
        self,
        pa: pyaudio.PyAudio,
        channel_id: str,
        label: str,
        sample_rate: int = 16000,
        frame_duration_ms: int = 30,
        vad_aggressiveness: int = 2,
        trailing_silence_ms: int = 900,
    ):
        self.pa = pa
        self.channel_id = channel_id
        self.label = label
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.chunk_size = int(sample_rate * frame_duration_ms / 1000)
        self.trailing_silence_ms = trailing_silence_ms
        self.trailing_silence_frames = max(1, trailing_silence_ms // frame_duration_ms)

        self.vad = webrtcvad.Vad(vad_aggressiveness)
        self.silence_frame = b"\x00" * (self.chunk_size * 2)
        self.input_queue: asyncio.Queue = asyncio.Queue(maxsize=96)
        self.input_stream: Optional[pyaudio.Stream] = None
        self.input_device_index: Optional[int] = None

        self.is_running = False
        self.is_muted = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._speech_hold_frames = 0

    def set_device(self, input_index: Optional[int]) -> None:
        self.input_device_index = input_index
        logger.info(f"[{self.label}] Input actualizado: {input_index}")

    def set_muted(self, muted: bool) -> None:
        self.is_muted = muted

    def _enqueue_payload(self, payload: bytes) -> None:
        try:
            self.input_queue.put_nowait(payload)
            return
        except asyncio.QueueFull:
            pass

        try:
            self.input_queue.get_nowait()
        except asyncio.QueueEmpty:
            pass

        try:
            self.input_queue.put_nowait(payload)
        except asyncio.QueueFull:
            pass

    def _drain_queue(self) -> None:
        while True:
            try:
                self.input_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    def _audio_callback(self, in_data, frame_count, time_info, status):
        if status:
            logger.warning(f"[{self.label}] Estado de stream de audio: {status}")

        if self.is_muted or self.input_device_index is None:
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
                    logger.warning(f"[{self.label}] Loop de asyncio no disponible; audio descartado.")
                    self._last_loop_warning = time.time()
                return (None, pyaudio.paContinue)

            self._loop.call_soon_threadsafe(self._enqueue_payload, payload)

            if is_speech and getattr(self, "_last_speech_log", 0) + 2 < time.time():
                logger.info(f"[{self.label}] Capturando voz...")
                self._last_speech_log = time.time()

        except Exception as exc:
            logger.error(f"[{self.label}] Error en callback de audio: {exc}")

        return (None, pyaudio.paContinue)

    async def start(self) -> bool:
        if self.input_device_index is None:
            logger.warning(f"[{self.label}] No hay dispositivo de entrada configurado.")
            return False

        if self.is_running:
            await self.stop()

        self._loop = asyncio.get_running_loop()
        self._speech_hold_frames = 0
        self._drain_queue()
        logger.info(f"[{self.label}] Iniciando captura (In: {self.input_device_index})")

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
            logger.info(f"[{self.label}] Canal de captura en marcha.")
            return True
        except Exception as exc:
            logger.error(f"[{self.label}] Fallo al abrir stream de audio: {exc}")
            self.is_running = False
            return False

    async def stop(self) -> None:
        if not self.is_running:
            self._loop = None
            self._speech_hold_frames = 0
            return

        logger.info(f"[{self.label}] Deteniendo canal de captura...")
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
        self._drain_queue()
        logger.info(f"[{self.label}] Canal detenido.")

    def snapshot(self) -> Dict[str, Optional[object]]:
        return {
            "device_index": self.input_device_index,
            "is_running": self.is_running,
            "is_muted": self.is_muted,
            "sample_rate": self.sample_rate,
        }


class AudioEngine:
    """
    Meeting-oriented audio manager.

    It keeps two capture lanes alive:
    - local: your microphone
    - remote: loopback / remote participant audio
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_duration_ms: int = 30,
        vad_aggressiveness: int = 2,
        trailing_silence_ms: int = 900,
    ):
        self.pa = pyaudio.PyAudio()
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.chunk_size = int(sample_rate * frame_duration_ms / 1000)
        self.is_muted = False

        self.channels = {
            "local": AudioInputChannel(
                pa=self.pa,
                channel_id="local",
                label="Your Audio",
                sample_rate=sample_rate,
                frame_duration_ms=frame_duration_ms,
                vad_aggressiveness=vad_aggressiveness,
                trailing_silence_ms=trailing_silence_ms,
            ),
            "remote": AudioInputChannel(
                pa=self.pa,
                channel_id="remote",
                label="Remote Audio",
                sample_rate=sample_rate,
                frame_duration_ms=frame_duration_ms,
                vad_aggressiveness=vad_aggressiveness,
                trailing_silence_ms=trailing_silence_ms,
            ),
        }

    def _normalize_name(self, name: str) -> str:
        normalized = unicodedata.normalize("NFKD", name or "")
        return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()

    def _classify_device(self, name: str, max_input_channels: int, max_output_channels: int):
        key = self._normalize_name(name)
        roles = []

        if max_input_channels > 0:
            if any(hint in key for hint in LOOPBACK_INPUT_HINTS):
                roles.append("loopback")
            if any(hint in key for hint in MICROPHONE_HINTS):
                roles.append("microphone_hint")

        if max_output_channels > 0:
            if any(hint in key for hint in VIRTUAL_OUTPUT_HINTS):
                roles.append("virtual_output")
            if any(hint in key for hint in MONITOR_OUTPUT_HINTS):
                roles.append("monitor_output_hint")

        if any(hint in key for hint in GENERIC_EXCLUDE_HINTS):
            roles.append("generic_mapper")

        return key, roles

    def get_devices(self):
        devices = {"input": [], "output": []}
        device_count = self.pa.get_device_count()

        for index in range(device_count):
            device_info = self.pa.get_device_info_by_index(index)
            name = device_info.get("name", f"Device {index}")
            max_input_channels = int(device_info.get("maxInputChannels", 0))
            max_output_channels = int(device_info.get("maxOutputChannels", 0))
            normalized_name, roles = self._classify_device(name, max_input_channels, max_output_channels)

            device = {
                "index": index,
                "name": name,
                "normalized_name": normalized_name,
                "roles": roles,
                "channels": {
                    "in": max_input_channels,
                    "out": max_output_channels,
                },
            }

            if max_input_channels > 0:
                devices["input"].append(device)
            if max_output_channels > 0:
                devices["output"].append(device)

        recommended = self._build_recommendations(devices)
        diagnostics = self._build_diagnostics(recommended)
        devices["recommended"] = recommended
        devices["diagnostics"] = diagnostics
        return devices

    def _score_device(self, device, preferred_roles, avoid_roles):
        score = 0
        roles = set(device.get("roles", []))

        for role in preferred_roles:
            if role in roles:
                score += 5

        for role in avoid_roles:
            if role in roles:
                score -= 6

        return score

    def _pick_best(self, devices, preferred_roles=(), avoid_roles=(), required_role=None):
        candidates = []
        for device in devices:
            roles = set(device.get("roles", []))
            if required_role and required_role not in roles:
                continue
            candidates.append((self._score_device(device, preferred_roles, avoid_roles), device))

        if not candidates:
            return None

        candidates.sort(key=lambda item: (item[0], item[1]["index"]), reverse=True)
        best_score, best_device = candidates[0]
        return best_device if best_score > -999 else None

    def _build_recommendations(self, devices):
        inputs = devices["input"]
        outputs = devices["output"]

        local_input = self._pick_best(
            inputs,
            preferred_roles=("microphone_hint",),
            avoid_roles=("loopback", "generic_mapper"),
        ) or self._pick_best(inputs, avoid_roles=("loopback", "generic_mapper"))

        remote_input = self._pick_best(
            inputs,
            preferred_roles=("loopback",),
            avoid_roles=("generic_mapper",),
            required_role="loopback",
        )

        call_output = self._pick_best(
            outputs,
            preferred_roles=("virtual_output",),
            avoid_roles=("generic_mapper",),
            required_role="virtual_output",
        ) or self._pick_best(outputs, avoid_roles=("generic_mapper",))

        monitor_output = self._pick_best(
            outputs,
            preferred_roles=("monitor_output_hint",),
            avoid_roles=("virtual_output", "generic_mapper"),
        ) or self._pick_best(outputs, avoid_roles=("virtual_output", "generic_mapper"))

        return {
            "your_input_device": local_input["index"] if local_input else None,
            "remote_input_device": remote_input["index"] if remote_input else None,
            "send_output_device": call_output["index"] if call_output else None,
            "monitor_output_device": monitor_output["index"] if monitor_output else None,
        }

    def _build_diagnostics(self, recommended):
        diagnostics = []

        if recommended["your_input_device"] is None:
            diagnostics.append(
                {
                    "level": "error",
                    "message": "No microphone input was detected. FluentBridge cannot capture your voice.",
                }
            )

        if recommended["remote_input_device"] is None:
            diagnostics.append(
                {
                    "level": "warning",
                    "message": (
                        "No loopback input was detected. For calls, enable Stereo Mix or install "
                        "VB-CABLE / VoiceMeeter to capture the remote participant cleanly."
                    ),
                }
            )

        if recommended["send_output_device"] is None:
            diagnostics.append(
                {
                    "level": "warning",
                    "message": (
                        "No dedicated call output was detected. Remote listeners may not receive the "
                        "translated voice unless you route TTS into a virtual cable."
                    ),
                }
            )

        if recommended["monitor_output_device"] is None:
            diagnostics.append(
                {
                    "level": "error",
                    "message": "No monitor output was detected. You need speakers or headphones for playback.",
                }
            )

        if not diagnostics:
            diagnostics.append(
                {
                    "level": "success",
                    "message": "Audio routing looks ready for a bilingual call.",
                }
            )

        return diagnostics

    def get_default_config(self):
        devices = self.get_devices()
        return {
            "mode": "meeting",
            "your_input_device": devices["recommended"]["your_input_device"],
            "remote_input_device": devices["recommended"]["remote_input_device"],
            "send_output_device": devices["recommended"]["send_output_device"],
            "monitor_output_device": devices["recommended"]["monitor_output_device"],
            "muted": self.is_muted,
        }

    async def _apply_channel_device(self, channel_key: str, input_index: Optional[int]) -> None:
        channel = self.channels[channel_key]
        device_changed = input_index != channel.input_device_index

        if device_changed:
            channel.set_device(input_index)

        if input_index is None:
            await channel.stop()
            return

        if device_changed or not channel.is_running:
            await channel.start()

    async def apply_config(
        self,
        your_input_device: Optional[int] = None,
        remote_input_device: Optional[int] = None,
    ) -> None:
        await self._apply_channel_device("local", your_input_device)
        await self._apply_channel_device("remote", remote_input_device)

    async def start(self, your_input_device: Optional[int] = None, remote_input_device: Optional[int] = None):
        defaults = self.get_default_config()

        if your_input_device is None:
            your_input_device = self.channels["local"].input_device_index
            if your_input_device is None:
                your_input_device = defaults["your_input_device"]

        if remote_input_device is None:
            remote_input_device = self.channels["remote"].input_device_index
            if remote_input_device is None:
                remote_input_device = defaults["remote_input_device"]

        await self.apply_config(
            your_input_device=your_input_device,
            remote_input_device=remote_input_device,
        )

    async def stop(self):
        await self.channels["local"].stop()
        await self.channels["remote"].stop()

    def set_muted(self, muted: bool) -> None:
        self.is_muted = muted
        for channel in self.channels.values():
            channel.set_muted(muted)

    def get_channel_queue(self, channel_key: str) -> asyncio.Queue:
        return self.channels[channel_key].input_queue

    def snapshot(self):
        return {
            "muted": self.is_muted,
            "channels": {key: channel.snapshot() for key, channel in self.channels.items()},
        }


if __name__ == "__main__":
    async def main():
        engine = AudioEngine()
        try:
            await engine.start()
            logger.info("Capturando 5 segundos de audio dual...")
            await asyncio.sleep(5)
        finally:
            await engine.stop()

    asyncio.run(main())
