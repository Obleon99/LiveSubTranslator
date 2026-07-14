"""Cattura dell'audio riprodotto dal sistema (qualsiasi player/browser) via WASAPI loopback.

Richiede Windows + PyAudioWPatch (fork di PyAudio con supporto al loopback WASAPI).
Non serve alcuna estensione per sito: cattura tutto ciò che esce dagli altoparlanti/cuffie,
quindi funziona con YouTube, Twitch, Kick o qualunque altra sorgente.
"""
from __future__ import annotations

import queue
import threading

import pyaudiowpatch as pyaudio

FRAMES_PER_BUFFER = 1024


class SystemAudioCapture:
    def __init__(self, device_name_filter: str = "", out_queue: queue.Queue | None = None):
        self.device_name_filter = device_name_filter.lower().strip()
        self.raw_queue: queue.Queue = out_queue if out_queue is not None else queue.Queue()

        self._pa: pyaudio.PyAudio | None = None
        self._stream = None
        self.sample_rate: int | None = None
        self.channels: int | None = None
        self._stop_event = threading.Event()

    def _pick_device(self, pa: pyaudio.PyAudio) -> dict:
        if self.device_name_filter:
            for dev in pa.get_loopback_device_info_generator():
                if self.device_name_filter in dev["name"].lower():
                    return dev
        return pa.get_default_wasapi_loopback()

    def start(self) -> None:
        self._pa = pyaudio.PyAudio()
        device = self._pick_device(self._pa)
        self.sample_rate = int(device["defaultSampleRate"])
        self.channels = int(device["maxInputChannels"])
        self._stop_event.clear()

        def callback(in_data, frame_count, time_info, status):
            if not self._stop_event.is_set():
                self.raw_queue.put(in_data)
            return (None, pyaudio.paContinue)

        self._stream = self._pa.open(
            format=pyaudio.paInt16,
            channels=self.channels,
            rate=self.sample_rate,
            input=True,
            input_device_index=device["index"],
            frames_per_buffer=FRAMES_PER_BUFFER,
            stream_callback=callback,
        )
        self._stream.start_stream()

    def stop(self) -> None:
        self._stop_event.set()
        if self._stream is not None:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None

    def __enter__(self) -> "SystemAudioCapture":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


def list_loopback_devices() -> list[dict]:
    """Elenca i dispositivi di loopback disponibili (utile per impostare AUDIO_DEVICE_NAME)."""
    pa = pyaudio.PyAudio()
    try:
        return list(pa.get_loopback_device_info_generator())
    finally:
        pa.terminate()
