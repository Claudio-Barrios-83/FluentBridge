import asyncio
import html
import inspect
import os
import time
from typing import AsyncGenerator, Optional

import pyaudio
from google.api_core import exceptions as google_exceptions
from google.cloud import speech
from google.cloud import texttospeech
from google.cloud import translate_v2 as translate
from loguru import logger


CREDENTIALS_PATH = "FluentBridge-feedbacksnap-4bac1efe1691.json"
if os.path.exists(CREDENTIALS_PATH):
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = CREDENTIALS_PATH


class GCPPipeline:
    """
    Speech-to-Text -> Translation -> Text-to-Speech pipeline for a single route.

    Multiple routes can run in parallel, each backed by its own input queue.
    """

    def __init__(
        self,
        audio_queue: asyncio.Queue,
        source_lang: str = "es-ES",
        target_lang: str = "en-US",
        output_device_index: Optional[int] = None,
        tts_voice_name: Optional[str] = None,
        on_translation: Optional[callable] = None,
        audio_chunk_bytes: int = 960,
        keepalive_timeout_s: float = 0.25,
        route_id: str = "default",
        route_label: str = "Live Route",
    ):
        self.audio_queue = audio_queue
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.output_device_index = output_device_index
        self.tts_voice_name = tts_voice_name
        self.on_translation = on_translation
        self.audio_chunk_bytes = audio_chunk_bytes
        self.keepalive_timeout_s = keepalive_timeout_s
        self.route_id = route_id
        self.route_label = route_label

        self.partial_translate_cooldown_s = 0.9
        self.partial_translate_min_chars = 8
        self.partial_translate_min_delta_chars = 6

        self.speech_client = None
        self.translate_client = None
        self.tts_client = None

        self.pa = pyaudio.PyAudio()
        self.is_running = False
        self.translation_cache = {}
        self.voice_cache = {}
        self.restart_stream_requested = False

    def _log(self, level: str, message: str) -> None:
        getattr(logger, level)(f"[{self.route_label}] {message}")

    def update_config(
        self,
        source_lang: Optional[str] = None,
        target_lang: Optional[str] = None,
        output_index: Optional[int] = None,
        tts_voice_name: Optional[str] = None,
    ):
        source_changed = bool(source_lang and source_lang != self.source_lang)
        target_changed = bool(target_lang and target_lang != self.target_lang)

        if source_lang:
            self.source_lang = source_lang
        if target_lang:
            self.target_lang = target_lang
        if output_index is not None:
            self.output_device_index = output_index
        if tts_voice_name is not None:
            self.tts_voice_name = tts_voice_name or None

        if source_changed:
            self.restart_stream_requested = True
            self._log("info", "Cambio de idioma origen detectado. Se reiniciara el stream de Speech-to-Text.")
        if source_changed or target_changed:
            self.translation_cache.clear()

        self._log(
            "info",
            f"Pipeline actualizado: {self.source_lang} -> {self.target_lang} (Out: {self.output_device_index})",
        )

    def _base_language_code(self, code: str) -> str:
        return code.split("-", 1)[0].lower()

    def _is_supported_tts_voice(self, voice_name: str) -> bool:
        allowed_families = ("Standard", "Wavenet", "Neural2")
        return any(family in voice_name for family in allowed_families)

    def _voice_matches_target_language(self, voice_name: str) -> bool:
        return voice_name.startswith(self.target_lang)

    def _drain_audio_queue(self):
        drained = 0
        while True:
            try:
                self.audio_queue.get_nowait()
                drained += 1
            except asyncio.QueueEmpty:
                break

        if drained:
            self._log("info", f"Descartados {drained} chunks pendientes tras reconfigurar el stream.")

    async def _ensure_clients(self):
        if self.speech_client is None:
            self.speech_client = speech.SpeechAsyncClient()
        if self.translate_client is None:
            self.translate_client = translate.Client()
        if self.tts_client is None:
            self.tts_client = texttospeech.TextToSpeechAsyncClient()

    async def _close_clients(self):
        for attr_name in ("speech_client", "tts_client"):
            client = getattr(self, attr_name)
            if client is None:
                continue

            transport = getattr(client, "transport", None)
            close = getattr(transport, "close", None)
            if close:
                result = close()
                if inspect.isawaitable(result):
                    await result

            setattr(self, attr_name, None)

        self.translate_client = None

    async def _audio_generator(self) -> AsyncGenerator[speech.StreamingRecognizeRequest, None]:
        self._log("info", "Generador de audio iniciado.")
        silence_frame = b"\x00" * self.audio_chunk_bytes

        while self.is_running and not self.restart_stream_requested:
            try:
                chunk = await asyncio.wait_for(self.audio_queue.get(), timeout=self.keepalive_timeout_s)
            except asyncio.TimeoutError:
                chunk = silence_frame

            yield speech.StreamingRecognizeRequest(audio_content=chunk)

    async def _play_audio(self, audio_content: bytes):
        if self.output_device_index is None:
            self._log("warning", "No hay dispositivo de salida configurado.")
            return

        try:
            stream = self.pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=24000,
                output=True,
                output_device_index=self.output_device_index,
            )
            stream.write(audio_content)
            stream.stop_stream()
            stream.close()
        except Exception as exc:
            self._log("error", f"Error al reproducir audio: {exc}")

    async def _translate_text(self, text: str) -> str:
        cache_key = (self.source_lang, self.target_lang, text)
        if cache_key in self.translation_cache:
            return self.translation_cache[cache_key]

        source = self._base_language_code(self.source_lang)
        target = self._base_language_code(self.target_lang)

        if source == target:
            return text

        response = await asyncio.to_thread(
            self.translate_client.translate,
            text,
            source_language=source,
            target_language=target,
            format_="text",
        )
        translated_text = html.unescape(response["translatedText"])
        self.translation_cache[cache_key] = translated_text

        if len(self.translation_cache) > 200:
            oldest_key = next(iter(self.translation_cache))
            self.translation_cache.pop(oldest_key, None)

        return translated_text

    async def _text_to_speech(self, text: str):
        try:
            await self._ensure_clients()
            synthesis_input = texttospeech.SynthesisInput(text=text)
            voice_kwargs = {
                "language_code": self.target_lang,
                "ssml_gender": texttospeech.SsmlVoiceGender.NEUTRAL,
            }
            if (
                self.tts_voice_name
                and self._is_supported_tts_voice(self.tts_voice_name)
                and self._voice_matches_target_language(self.tts_voice_name)
            ):
                voice_kwargs["name"] = self.tts_voice_name

            voice = texttospeech.VoiceSelectionParams(**voice_kwargs)
            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.LINEAR16,
                sample_rate_hertz=24000,
            )

            response = await self.tts_client.synthesize_speech(
                input=synthesis_input,
                voice=voice,
                audio_config=audio_config,
            )

            asyncio.create_task(self._play_audio(response.audio_content))
        except Exception as exc:
            self._log("error", f"Error en Google TTS: {exc}")

    async def _emit_translation(self, text: str, is_final: bool, transcript: str):
        if not self.on_translation:
            return

        self.on_translation(
            {
                "route_id": self.route_id,
                "route_label": self.route_label,
                "text": text,
                "is_final": is_final,
                "source": self.source_lang,
                "target": self.target_lang,
                "timestamp": time.time(),
                "transcript": transcript,
            }
        )

    async def list_tts_voices(self, language_code: Optional[str] = None):
        await self._ensure_clients()
        resolved_language = language_code or self.target_lang
        if resolved_language in self.voice_cache:
            return self.voice_cache[resolved_language]

        response = await self.tts_client.list_voices(language_code=resolved_language)

        voices = []
        for voice in response.voices:
            if resolved_language and resolved_language not in voice.language_codes:
                continue
            if not self._is_supported_tts_voice(voice.name):
                continue

            voices.append(
                {
                    "name": voice.name,
                    "language_codes": list(voice.language_codes),
                    "gender": texttospeech.SsmlVoiceGender(voice.ssml_gender).name,
                    "sample_rate_hertz": voice.natural_sample_rate_hertz,
                }
            )

        voices.sort(key=lambda item: item["name"])
        self.voice_cache[resolved_language] = voices
        return voices

    async def run_pipeline(self):
        if self.is_running:
            self._log("warning", "run_pipeline fue invocado mientras el pipeline ya estaba activo.")
            return

        self.is_running = True
        self._log("info", f"Iniciando pipeline de GCP ({self.source_lang} -> {self.target_lang})")
        await self._ensure_clients()

        try:
            while self.is_running:
                try:
                    self.restart_stream_requested = False
                    recognition_config = speech.RecognitionConfig(
                        encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
                        sample_rate_hertz=16000,
                        language_code=self.source_lang,
                        enable_automatic_punctuation=True,
                    )
                    streaming_config = speech.StreamingRecognitionConfig(
                        config=recognition_config,
                        interim_results=True,
                        single_utterance=False,
                    )
                    initial_request = speech.StreamingRecognizeRequest(streaming_config=streaming_config)

                    async def request_generator():
                        self._log("info", "Enviando configuracion inicial...")
                        yield initial_request
                        self._log("info", "Configuracion enviada, esperando audio...")
                        async for req in self._audio_generator():
                            yield req

                    self._log("info", "Estableciendo conexion con Google Speech-to-Text...")
                    stream = await self.speech_client.streaming_recognize(requests=request_generator())
                    self._log("info", "Conexion establecida. Esperando respuestas...")

                    last_partial = ""
                    last_partial_translation_at = 0.0

                    async for response in stream:
                        if not self.is_running:
                            break
                        if self.restart_stream_requested:
                            self._log("info", "Reiniciando stream de Speech-to-Text para aplicar nueva configuracion.")
                            break

                        if not response.results:
                            continue

                        for result in response.results:
                            if not result.alternatives:
                                continue

                            transcript = result.alternatives[0].transcript.strip()
                            if not transcript:
                                continue

                            if result.is_final:
                                self._log("info", f"TRANSCRIPT FINAL: {transcript}")
                                translated_text = await self._translate_text(transcript)
                                await self._emit_translation(translated_text, True, transcript)
                                self._log("success", f"FINAL: {translated_text}")
                                asyncio.create_task(self._text_to_speech(translated_text))
                                last_partial = ""
                                last_partial_translation_at = 0.0
                            else:
                                now = time.time()
                                if transcript == last_partial:
                                    continue
                                if len(transcript) < self.partial_translate_min_chars:
                                    last_partial = transcript
                                    continue
                                if last_partial and abs(len(transcript) - len(last_partial)) < self.partial_translate_min_delta_chars:
                                    if now - last_partial_translation_at < self.partial_translate_cooldown_s:
                                        last_partial = transcript
                                        continue
                                last_partial = transcript
                                last_partial_translation_at = now
                                self._log("info", f"TRANSCRIPT PARCIAL: {transcript}")
                                translated_text = await self._translate_text(transcript)
                                await self._emit_translation(translated_text, False, transcript)

                    if self.restart_stream_requested and self.is_running:
                        self._drain_audio_queue()
                        continue

                except google_exceptions.PermissionDenied as exc:
                    self._log(
                        "error",
                        f"Speech-to-Text API deshabilitada o sin permisos: {exc}. "
                        "Habilita speech.googleapis.com para el proyecto actual.",
                    )
                    break
                except Exception as exc:
                    if not self.is_running:
                        break

                    import traceback

                    error_details = traceback.format_exc()
                    self._log("error", f"Error critico en el stream: {exc}\n{error_details}")
                    self._log("warning", "Reconectando en 3s...")
                    await asyncio.sleep(3)
        finally:
            self.is_running = False

    async def stop(self):
        self.is_running = False
        await self._close_clients()
        self._log("info", "Pipeline de GCP detenido.")


if __name__ == "__main__":
    async def main():
        queue = asyncio.Queue()
        pipeline = GCPPipeline(queue)
        try:
            await pipeline.run_pipeline()
        except KeyboardInterrupt:
            await pipeline.stop()

    asyncio.run(main())
