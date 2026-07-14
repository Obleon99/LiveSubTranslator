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

import config
from onenote.auth import get_access_token

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
ROWS_TARGET_ID = "livesub-rows"


def list_sections() -> list[dict]:
    """Elenca notebook/sezioni OneNote disponibili, per trovare ONENOTE_SECTION_ID."""
    token = get_access_token()
    resp = requests.get(
        f"{GRAPH_BASE}/me/onenote/sections",
        headers={"Authorization": f"Bearer {token}"},
        params={"$select": "id,displayName,parentNotebook"},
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
    ):
        self.section_id = section_id or config.ONENOTE_SECTION_ID
        self.page_title = page_title or config.ONENOTE_PAGE_TITLE
        self.flush_seconds = flush_seconds or config.ONENOTE_FLUSH_SECONDS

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
        body_html = (
            "<html><head><title>{title}</title></head><body>"
            "<p>Trascrizione live avviata il {ts}</p>"
            "<table><tr><th>Ora</th><th>Originale</th><th>Traduzione</th></tr>"
            '<tbody data-id="{target}"></tbody></table>'
            "</body></html>"
        ).format(
            title=html.escape(self.page_title),
            ts=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            target=ROWS_TARGET_ID,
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

        rows_html = "".join(
            "<tr><td>{ts}</td><td>{orig}</td><td>{trans}</td></tr>".format(
                ts=html.escape(ts), orig=html.escape(orig), trans=html.escape(trans)
            )
            for ts, orig, trans in rows
        )
        commands = [{"target": ROWS_TARGET_ID, "action": "append", "content": rows_html}]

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
            # non blocca la pipeline: le righe non scritte tornano in coda per il prossimo giro
            with self._lock:
                self._pending = rows + self._pending
