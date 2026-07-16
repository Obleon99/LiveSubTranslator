"""Scrittura in tempo reale (batch) su una pagina OneNote via Microsoft Graph API.

Il testo viene accumulato in due paragrafi che crescono nel tempo (originale e
traduzione), rispecchiando l'overlay a due box. La Graph API non permette il PATCH
su target custom (data-id) — l'unico target affidabile è lo speciale "body" — quindi
ogni flush rigenera l'intero contenuto della pagina dai buffer accumulati e lo
sostituisce con "action": "replace". I flush avvengono ogni `flush_seconds` secondi
(non per ogni singola frase) per rispettare i rate limit di Graph.
"""
from __future__ import annotations

import datetime
import html
import threading

import requests

from typing import Callable, Optional

import config
from onenote.auth import get_access_token

GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def list_sections() -> list[dict]:
    """Elenca notebook/sezioni OneNote disponibili, con il nome del notebook incluso."""
    token = get_access_token()
    resp = requests.get(
        f"{GRAPH_BASE}/me/onenote/sections",
        headers={"Authorization": f"Bearer {token}"},
        params={"$select": "id,displayName", "$expand": "parentNotebook($select=displayName)"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json().get("value", [])


class OneNoteWriter:
    def __init__(
        self,
        section_id: str | None = None,
        page_title: str | None = None,
        flush_seconds: int | None = None,
        on_error: Optional[Callable[[str], None]] = None,
    ):
        self.section_id = section_id or config.ONENOTE_SECTION_ID
        self.page_title = page_title or config.ONENOTE_PAGE_TITLE
        self.flush_seconds = flush_seconds or config.ONENOTE_FLUSH_SECONDS
        self.on_error = on_error

        self._token: str | None = None
        self._page_id: str | None = None
        self._created_ts: str | None = None
        self._original_parts: list[str] = []
        self._translation_parts: list[str] = []
        # version, non un semplice bool: se arriva nuovo testo mentre una PATCH è
        # ancora in volo, il suo completamento non deve "spegnere" il segnale di
        # modifica accumulato nel frattempo (altrimenti quella frase non verrebbe
        # mai inviata al giro successivo)
        self._version = 0
        self._sent_version = 0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _headers(self, refresh: bool = False) -> dict:
        if refresh or not self._token:
            self._token = get_access_token()
        return {"Authorization": f"Bearer {self._token}"}

    def _body_inner_html(self) -> str:
        original_text = html.escape(" ".join(self._original_parts)) or "(in ascolto...)"
        translation_text = html.escape(" ".join(self._translation_parts)) or "(nessuna traduzione ancora)"
        return (
            "<p>Trascrizione live avviata il {ts}</p>"
            "<p><b>ORIGINALE</b></p>"
            "<p>{orig}</p>"
            "<p><b>TRADUZIONE</b></p>"
            "<p>{trans}</p>"
        ).format(ts=self._created_ts, orig=original_text, trans=translation_text)

    def _create_page(self) -> str:
        if not self.section_id:
            raise RuntimeError(
                "ONENOTE_SECTION_ID non configurato. Esegui scripts/test_onenote.py per elencare "
                "le sezioni disponibili e trovare l'ID da mettere in .env."
            )
        self._created_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        body_html = "<html><head><title>{title}</title></head><body>{inner}</body></html>".format(
            title=html.escape(self.page_title), inner=self._body_inner_html()
        )

        resp = requests.post(
            f"{GRAPH_BASE}/me/onenote/sections/{self.section_id}/pages",
            headers={**self._headers(), "Content-Type": "application/xhtml+xml"},
            data=body_html.encode("utf-8"),
            timeout=15,
        )
        if resp.status_code == 401:
            resp = requests.post(
                f"{GRAPH_BASE}/me/onenote/sections/{self.section_id}/pages",
                headers={**self._headers(refresh=True), "Content-Type": "application/xhtml+xml"},
                data=body_html.encode("utf-8"),
                timeout=15,
            )
        resp.raise_for_status()
        return resp.json()["id"]

    def start(self) -> None:
        self._page_id = self._create_page()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=self.flush_seconds + 5)
            self._thread = None
        self._flush()

    def enqueue(self, original: str, translation: str) -> None:
        with self._lock:
            if original:
                self._original_parts.append(original.strip())
            if translation:
                self._translation_parts.append(translation.strip())
            self._version += 1

    def _run(self) -> None:
        while not self._stop_event.wait(self.flush_seconds):
            self._flush()

    def _flush(self) -> None:
        with self._lock:
            if self._version == self._sent_version or self._page_id is None:
                return
            version_to_send = self._version
            body_inner = self._body_inner_html()

        commands = [{"target": "body", "action": "replace", "content": body_inner}]

        resp = requests.patch(
            f"{GRAPH_BASE}/me/onenote/pages/{self._page_id}/content",
            headers={**self._headers(), "Content-Type": "application/json"},
            json=commands,
            timeout=15,
        )
        if resp.status_code == 401:
            resp = requests.patch(
                f"{GRAPH_BASE}/me/onenote/pages/{self._page_id}/content",
                headers={**self._headers(refresh=True), "Content-Type": "application/json"},
                json=commands,
                timeout=15,
            )

        if resp.status_code < 400:
            with self._lock:
                # non un semplice "= False": se nel frattempo è arrivato altro
                # testo (self._version è avanzato oltre version_to_send), il
                # buffer resta "sporco" e il prossimo giro rimanda tutto,
                # incluso quanto accumulato durante questa richiesta
                self._sent_version = max(self._sent_version, version_to_send)
        else:
            if self.on_error:
                self.on_error(f"HTTP {resp.status_code}: {resp.text[:200]}")
