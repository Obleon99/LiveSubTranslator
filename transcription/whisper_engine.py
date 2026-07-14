"""Trascrizione locale dei segmenti audio con faster-whisper (rileva anche la lingua)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from faster_whisper import WhisperModel

import config


@dataclass
class TranscriptionResult:
    text: str
    language: str
    language_probability: float


class WhisperEngine:
    def __init__(self, model_size: str | None = None, device: str | None = None):
        device = device or config.WHISPER_DEVICE
        compute_type = "int8" if device == "cpu" else "float16"
        self.model = WhisperModel(
            model_size or config.WHISPER_MODEL_SIZE,
            device=device,
            compute_type=compute_type,
        )

    def transcribe(self, audio: np.ndarray) -> TranscriptionResult | None:
        """audio: mono float32 a 16kHz. Ritorna None se non è stato riconosciuto parlato."""
        segments, info = self.model.transcribe(
            audio,
            vad_filter=True,
            beam_size=5,
            condition_on_previous_text=False,
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        if not text:
            return None
        return TranscriptionResult(
            text=text,
            language=info.language,
            language_probability=info.language_probability,
        )
