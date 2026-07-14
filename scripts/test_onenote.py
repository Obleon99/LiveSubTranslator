"""Verifica il login Microsoft Graph e la sezione OneNote configurata.

Se ONENOTE_SECTION_ID non e' impostato in .env, elenca le sezioni disponibili
con i relativi ID cosi' da poterne copiare uno. Se e' gia' impostato, scrive
una riga di prova sulla pagina "Live Subtitles".
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from onenote.writer import OneNoteWriter, list_sections  # noqa: E402


def main() -> None:
    print("Elenco sezioni OneNote disponibili (potrebbe aprirsi il login Microsoft)...\n")
    sections = list_sections()
    for sec in sections:
        notebook = sec.get("parentNotebook", {}).get("displayName", "?")
        print(f"  Notebook: {notebook:30s} Sezione: {sec['displayName']:25s} ID: {sec['id']}")

    if not config.ONENOTE_SECTION_ID:
        print("\nONENOTE_SECTION_ID non impostato in .env: copia uno degli ID sopra e incollalo in .env.")
        return

    print(f"\nScrivo una riga di test sulla sezione configurata (ID: {config.ONENOTE_SECTION_ID})...")
    writer = OneNoteWriter(flush_seconds=1)
    writer.start()
    writer.enqueue("Hello, this is a test.", "Ciao, questo è un test.")
    time.sleep(2)
    writer.stop()
    print("Fatto. Controlla la pagina 'Live Subtitles' su OneNote.")


if __name__ == "__main__":
    main()
