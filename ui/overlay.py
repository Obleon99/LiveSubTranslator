"""Overlay tkinter leggero, sempre in primo piano, con sottotitoli live + controlli.

Le altre thread (audio/trascrizione/traduzione) non toccano mai i widget
direttamente: mettono aggiornamenti in `update_queue` e il mainloop di Tk li
applica con `after()`, che è l'unico modo thread-safe di aggiornare Tkinter.
"""
from __future__ import annotations

import queue
import tkinter as tk
from typing import Callable, Optional

MAX_TEXT_LINES = 400


class SubtitleOverlay:
    def __init__(
        self,
        on_start: Optional[Callable[[], None]] = None,
        on_stop: Optional[Callable[[], None]] = None,
    ):
        self.update_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self.on_start = on_start
        self.on_stop = on_stop
        self._running = False

        self.root = tk.Tk()
        self.root.title("LiveSubTranslator")
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        self.root.geometry("900x260+80+80")
        self.root.configure(bg="#111111")
        self.root.minsize(420, 160)

        self._build_controls()
        self._build_subtitle_area()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_queue)

    # ---- costruzione UI -------------------------------------------------

    def _build_subtitle_area(self) -> None:
        self.text_widget = tk.Text(
            self.root,
            bg="#111111",
            fg="#f5f5f5",
            font=("Segoe UI", 11),
            wrap="word",
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=8,
        )
        self.text_widget.pack(fill="both", expand=True)
        self.text_widget.tag_configure("meta", foreground="#777777", font=("Segoe UI", 8))
        self.text_widget.tag_configure("orig", foreground="#9ecbff")
        self.text_widget.tag_configure("trans", foreground="#ffffff", font=("Segoe UI", 11, "bold"))
        self.text_widget.configure(state="disabled")

    def _build_controls(self) -> None:
        bar = tk.Frame(self.root, bg="#1a1a1a")
        bar.pack(fill="x", side="bottom")

        self.status_label = tk.Label(
            bar, text="Pronto", bg="#1a1a1a", fg="#aaaaaa", font=("Segoe UI", 9), anchor="w"
        )
        self.status_label.pack(side="left", padx=8, pady=6, fill="x", expand=True)

        self.toggle_btn = tk.Button(
            bar, text="▶ Avvia", command=self._toggle, bg="#2d7d46", fg="white", bd=0, padx=14
        )
        self.toggle_btn.pack(side="right", padx=8, pady=6)

    # ---- eventi -----------------------------------------------------------

    def _toggle(self) -> None:
        if not self._running:
            self._running = True
            self.toggle_btn.configure(text="■ Ferma", bg="#a83232")
            self.set_status("Avvio in corso...")
            if self.on_start:
                self.on_start()
        else:
            self._running = False
            self.toggle_btn.configure(text="▶ Avvia", bg="#2d7d46")
            self.set_status("Fermato")
            if self.on_stop:
                self.on_stop()

    def _on_close(self) -> None:
        if self._running and self.on_stop:
            self.on_stop()
        self.root.destroy()

    # ---- API pubblica thread-safe ------------------------------------------

    def set_status(self, text: str) -> None:
        self.update_queue.put(("status", text))

    def add_line(self, original: str, translation: str | None, language: str | None) -> None:
        self.update_queue.put(("line", (original, translation, language)))

    def notify_stopped(self) -> None:
        """Riporta pulsante/stato a 'fermo', anche se lo stop non è partito
        da un click (es. la pipeline si ferma da sola dopo un errore)."""
        self.update_queue.put(("stopped", None))

    def run(self) -> None:
        self.root.mainloop()

    # ---- rendering (solo dal thread Tk, via after()) -----------------------

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.update_queue.get_nowait()
                if kind == "status":
                    self.status_label.configure(text=payload)
                elif kind == "line":
                    self._render_line(*payload)
                elif kind == "stopped":
                    self._running = False
                    self.toggle_btn.configure(text="▶ Avvia", bg="#2d7d46")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _render_line(self, original: str, translation: str | None, language: str | None) -> None:
        self.text_widget.configure(state="normal")
        meta = f"[{language}] " if language else ""
        self.text_widget.insert("end", meta, "meta")
        self.text_widget.insert("end", f"{original}\n", "orig")
        if translation:
            self.text_widget.insert("end", f"  → {translation}\n\n", "trans")
        else:
            self.text_widget.insert("end", "\n")

        line_count = int(self.text_widget.index("end-1c").split(".")[0])
        if line_count > MAX_TEXT_LINES:
            self.text_widget.delete("1.0", "3.0")

        self.text_widget.see("end")
        self.text_widget.configure(state="disabled")
