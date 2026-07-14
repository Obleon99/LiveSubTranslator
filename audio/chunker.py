"""Segmenta l'audio grezzo in frasi/segmenti basandosi sulle pause di silenzio.

Whisper non è un motore di trascrizione "streaming" parola-per-parola: funziona
meglio su segmenti autonomi. Questo modulo emula la cadenza dei sottotitoli live
(YouTube, ecc.) rilevando le pause naturali del parlato.
"""
from __future__ import annotations

import queue
import threading

import numpy as np

WHISPER_SAMPLE_RATE = 16000
DISCARD_SILENCE_AFTER_SECONDS = 2.0


def resample_mono(raw_bytes: bytes, channels: int, orig_rate: int) -> np.ndarray:
    audio = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if orig_rate != WHISPER_SAMPLE_RATE and audio.size > 1:
        duration = audio.size / orig_rate
        target_len = max(int(duration * WHISPER_SAMPLE_RATE), 1)
        orig_idx = np.linspace(0, audio.size - 1, num=audio.size)
        target_idx = np.linspace(0, audio.size - 1, num=target_len)
        audio = np.interp(target_idx, orig_idx, audio).astype(np.float32)
    return audio


class SpeechChunker:
    def __init__(
        self,
        raw_queue: queue.Queue,
        segment_queue: queue.Queue,
        sample_rate: int,
        channels: int,
        silence_threshold: float = 0.008,
        min_silence_duration: float = 0.6,
        min_segment_duration: float = 0.4,
        max_segment_duration: float = 12.0,
    ):
        self.raw_queue = raw_queue
        self.segment_queue = segment_queue
        self.sample_rate = sample_rate
        self.channels = channels
        self.silence_threshold = silence_threshold
        self.min_silence_duration = min_silence_duration
        self.min_segment_duration = min_segment_duration
        self.max_segment_duration = max_segment_duration

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        buffer = np.array([], dtype=np.float32)
        silence_run = 0.0
        speech_started = False

        while not self._stop_event.is_set():
            try:
                raw = self.raw_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            chunk = resample_mono(raw, self.channels, self.sample_rate)
            if chunk.size == 0:
                continue
            buffer = np.concatenate([buffer, chunk])

            chunk_rms = float(np.sqrt(np.mean(np.square(chunk))))
            chunk_duration = chunk.size / WHISPER_SAMPLE_RATE

            if chunk_rms >= self.silence_threshold:
                speech_started = True
                silence_run = 0.0
            else:
                silence_run += chunk_duration

            buffer_duration = buffer.size / WHISPER_SAMPLE_RATE

            should_flush = speech_started and (
                (silence_run >= self.min_silence_duration and buffer_duration >= self.min_segment_duration)
                or buffer_duration >= self.max_segment_duration
            )

            if should_flush:
                self.segment_queue.put(buffer.copy())
                buffer = np.array([], dtype=np.float32)
                silence_run = 0.0
                speech_started = False
            elif not speech_started and buffer_duration > DISCARD_SILENCE_AFTER_SECONDS:
                buffer = np.array([], dtype=np.float32)

        if speech_started and buffer.size / WHISPER_SAMPLE_RATE >= self.min_segment_duration:
            self.segment_queue.put(buffer.copy())
