"""Verifica la cattura audio di sistema: registra qualche secondo e salva un wav.

Esegui con un video/audio in riproduzione, poi riascolta il file generato per
controllare che non sia silenzioso.
"""
from __future__ import annotations

import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from audio.capture import SystemAudioCapture, list_loopback_devices  # noqa: E402

OUTPUT_PATH = Path(__file__).resolve().parent.parent / "test_capture.wav"
DURATION_SECONDS = 5


def main() -> None:
    print("Dispositivi di loopback disponibili:")
    for dev in list_loopback_devices():
        print(f"  - {dev['name']}")

    print(f"\nRegistro {DURATION_SECONDS}s di audio di sistema (assicurati che un video sia in riproduzione)...")
    capture = SystemAudioCapture(device_name_filter=config.AUDIO_DEVICE_NAME)
    capture.start()
    time.sleep(DURATION_SECONDS)
    capture.stop()

    frames = []
    while not capture.raw_queue.empty():
        frames.append(capture.raw_queue.get())

    if not frames:
        print("Nessun dato audio catturato: controlla il dispositivo di output predefinito di Windows.")
        return

    with wave.open(str(OUTPUT_PATH), "wb") as wf:
        wf.setnchannels(capture.channels)
        wf.setsampwidth(2)  # int16
        wf.setframerate(capture.sample_rate)
        wf.writeframes(b"".join(frames))

    print(f"Salvato: {OUTPUT_PATH} (canali={capture.channels}, sample_rate={capture.sample_rate})")
    print("Riproducilo per verificare che contenga l'audio del video.")


if __name__ == "__main__":
    main()
