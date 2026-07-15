"""Orchestratore: collega cattura audio, segmentazione, trascrizione, traduzione,
overlay e scrittura OneNote tramite code thread-safe.
"""
from __future__ import annotations

import queue
import threading

import config
from audio.capture import SystemAudioCapture
from audio.chunker import SpeechChunker
from onenote.writer import OneNoteWriter, list_sections
from transcription.whisper_engine import WhisperEngine
from translation.argos_translator import ArgosTranslator
from ui.overlay import SubtitleOverlay


class Pipeline:
    def __init__(self, overlay: SubtitleOverlay):
        self.overlay = overlay
        self.capture: SystemAudioCapture | None = None
        self.chunker: SpeechChunker | None = None
        self.whisper: WhisperEngine | None = None
        self.translator: ArgosTranslator | None = None
        self.onenote: OneNoteWriter | None = None

        self.segment_queue: queue.Queue = queue.Queue()
        self._worker_thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    # Le due entry point sono non bloccanti: fanno tutto il lavoro pesante
    # (caricamento modello, login Microsoft, apertura stream audio) in un
    # thread separato per non congelare la finestra Tkinter.
    def start(self) -> None:
        threading.Thread(target=self._start_blocking, daemon=True).start()

    def stop(self) -> None:
        threading.Thread(target=self._stop_blocking, daemon=True).start()

    def _start_blocking(self) -> None:
        problems = config.validate_for_pipeline()
        if problems:
            self._stop_blocking(final_status="Errore config: " + "; ".join(problems))
            return

        try:
            self.overlay.set_status("Carico il modello Whisper (puo' richiedere qualche minuto la prima volta)...")
            self.whisper = WhisperEngine()

            self.translator = ArgosTranslator()

            self.overlay.set_status("Login Microsoft / apertura pagina OneNote...")
            self.onenote = OneNoteWriter(
                section_id=self.overlay.get_selected_section_id(),
                on_error=lambda msg: self.overlay.set_status(f"Errore scrittura OneNote: {msg}"),
            )
            self.onenote.start()

            self.overlay.set_status("Avvio cattura audio di sistema...")
            self.capture = SystemAudioCapture(device_name_filter=config.AUDIO_DEVICE_NAME)
            self.capture.start()

            self.chunker = SpeechChunker(
                raw_queue=self.capture.raw_queue,
                segment_queue=self.segment_queue,
                sample_rate=self.capture.sample_rate,
                channels=self.capture.channels,
            )
            self.chunker.start()

            self._stop_event.clear()
            self._worker_thread = threading.Thread(target=self._process_loop, daemon=True)
            self._worker_thread.start()

            self.overlay.set_status("In ascolto...")
        except Exception as exc:  # noqa: BLE001
            self._stop_blocking(final_status=f"Errore all'avvio: {exc}")

    def _process_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                audio = self.segment_queue.get(timeout=0.3)
            except queue.Empty:
                continue

            try:
                result = self.whisper.transcribe(audio)
            except Exception as exc:  # noqa: BLE001
                self.overlay.set_status(f"Errore trascrizione: {exc}")
                continue
            if result is None:
                continue

            translation = None
            if result.language != config.TARGET_LANGUAGE:
                try:
                    translation = self.translator.translate(result.text, source_language=result.language)
                except Exception as exc:  # noqa: BLE001
                    translation = f"[errore traduzione: {exc}]"

            self.overlay.add_line(result.text, translation, result.language)
            if self.onenote is not None:
                self.onenote.enqueue(result.text, translation or "")

    def _stop_blocking(self, final_status: str = "Fermato") -> None:
        self._stop_event.set()
        if self.chunker is not None:
            self.chunker.stop()
        if self.capture is not None:
            self.capture.stop()
        if self.onenote is not None:
            self.onenote.stop()
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=2)
        self.overlay.notify_stopped()
        self.overlay.set_status(final_status)


def _load_onenote_sections(overlay: SubtitleOverlay) -> None:
    try:
        sections = list_sections()
    except Exception as exc:  # noqa: BLE001
        overlay.set_section_options([], None)
        overlay.set_status(f"Errore caricamento sezioni OneNote: {exc}")
        return

    options = [
        (f"{sec.get('parentNotebook', {}).get('displayName', '?')} › {sec['displayName']}", sec["id"])
        for sec in sections
    ]
    overlay.set_section_options(options, config.ONENOTE_SECTION_ID)


def build_app() -> SubtitleOverlay:
    overlay = SubtitleOverlay()
    pipeline = Pipeline(overlay)
    overlay.on_start = pipeline.start
    overlay.on_stop = pipeline.stop
    threading.Thread(target=_load_onenote_sections, args=(overlay,), daemon=True).start()
    return overlay
