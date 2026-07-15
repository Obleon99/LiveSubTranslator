"""Scrittura in tempo reale (batch) su una pagina OneNote via Microsoft Graph API.

Le righe vengono raggruppate e inviate ogni `flush_seconds` secondi (non per ogni
singola parola) per rispettare i rate limit di Graph e restare affidabili.
"""
from __future__ import annotations

import datetime
import html
import threading
import time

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
        self._pending: list[tuple[str, str, str]] = []
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _headers(self, refresh: bool = False) -> dict:
        if refresh or not self._token:
            self._token = get_access_token()
        return {"Authorization": f"Bearer {self._token}"}

    def _create_page(self) -> str:
        if not self.section_id:
            raise RuntimeError(
                "ONENOTE_SECTION_ID non configurato. Esegui scripts/test_onenote.py per elencare "
                "le sezioni disponibili e trovare l'ID da mettere in .env."
            )
        # Nota: la Graph API di OneNote non accetta target custom (data-id) per il PATCH
        # di contenuto ("target element is not a valid updateable element", anche su
        # elementi che esistono e persistono) — l'unico target affidabile è lo speciale
        # "body", che appende in fondo alla pagina.
        body_html = (
            "<html><head><title>{title}</title></head><body>"
            "<p>Trascrizione live avviata il {ts}</p>"
            "</body></html>"
        ).format(
            title=html.escape(self.page_title),
            ts=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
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
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self._pending.append((timestamp, original, translation))

    def _run(self) -> None:
        while not self._stop_event.wait(self.flush_seconds):
            self._flush()

    def _flush(self) -> None:
        with self._lock:
            if not self._pending or self._page_id is None:
                return
            rows = self._pending
            self._pending = []

        rows_html = "".join(self._row_html(ts, orig, trans) for ts, orig, trans in rows)
        commands = [{"target": "body", "action": "append", "content": rows_html}]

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

        if resp.status_code >= 400:
            # le righe non scritte tornano in coda per il prossimo giro; l'errore viene
            # comunque segnalato subito, altrimenti un fallimento persistente passa inosservato
            with self._lock:
                self._pending = rows + self._pending
            if self.on_error:
                self.on_error(f"HTTP {resp.status_code}: {resp.text[:200]}")

    @staticmethod
    def _row_html(ts: str, orig: str, trans: str) -> str:
        line = (
            '<p style="margin-bottom:0"><span style="color:#888888;font-size:9pt">[{ts}]</span> '
            "{orig}</p>"
        ).format(ts=html.escape(ts), orig=html.escape(orig))
        if trans:
            line += (
                '<p style="margin-top:0;margin-left:16px"><b>→ {trans}</b></p>'
            ).format(trans=html.escape(trans))
        return line
