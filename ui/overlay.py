"""Overlay tkinter leggero, sempre in primo piano, con sottotitoli live + controlli.

Le altre thread (audio/trascrizione/traduzione) non toccano mai i widget
direttamente: mettono aggiornamenti in `update_queue` e il mainloop di Tk li
applica con `after()`, che è l'unico modo thread-safe di aggiornare Tkinter.
"""
from __future__ import annotations

import queue
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

MAX_BOX_CHARS = 6000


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
        self._section_options: dict[str, str] = {}

        self.root = tk.Tk()
        self.root.title("LiveSubTranslator")
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        self.root.geometry("900x420+80+80")
        self.root.configure(bg="#111111")
        self.root.minsize(420, 240)

        self._build_controls()
        self._build_subtitle_area()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_queue)

    # ---- costruzione UI -------------------------------------------------

    def _build_subtitle_area(self) -> None:
        # Griglia con due righe di peso uguale: garantisce uno split 50/50 fisso,
        # a differenza di pack() dove il primo box occuperebbe tutto lo spazio
        # richiesto "naturalmente" dal widget Text prima che il secondo sia disegnato.
        container = tk.Frame(self.root, bg="#111111")
        container.pack(fill="both", expand=True)
        container.grid_rowconfigure(0, weight=1)
        container.grid_rowconfigure(2, weight=1)
        container.grid_columnconfigure(0, weight=1)

        self.orig_widget = self._build_text_box(container, 0, "ORIGINALE", "#9ecbff", bold=False)
        tk.Frame(container, bg="#2a2a2a", height=1).grid(row=1, column=0, sticky="ew")
        self.trans_widget = self._build_text_box(container, 2, "TRADUZIONE", "#ffffff", bold=True)

    @staticmethod
    def _build_text_box(parent: tk.Frame, row: int, label: str, fg: str, bold: bool) -> tk.Text:
        box = tk.Frame(parent, bg="#111111")
        box.grid(row=row, column=0, sticky="nsew")
        box.grid_rowconfigure(1, weight=1)
        box.grid_columnconfigure(0, weight=1)

        tk.Label(
            box, text=label, bg="#111111", fg="#555555", font=("Segoe UI", 8, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="ew", padx=10, pady=(6, 0))

        text_widget = tk.Text(
            box,
            height=1,
            bg="#111111",
            fg=fg,
            font=("Segoe UI", 11, "bold" if bold else "normal"),
            wrap="word",
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=4,
        )
        text_widget.grid(row=1, column=0, sticky="nsew", padx=0, pady=4)
        text_widget.configure(state="disabled")
        return text_widget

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

        self.section_var = tk.StringVar(value="Caricamento sezioni OneNote...")
        self.section_combo = ttk.Combobox(
            bar, textvariable=self.section_var, state="disabled", width=32, values=[]
        )
        self.section_combo.pack(side="right", padx=(8, 0), pady=6)

    # ---- eventi -----------------------------------------------------------

    def _toggle(self) -> None:
        if not self._running:
            self._running = True
            self.toggle_btn.configure(text="■ Ferma", bg="#a83232")
            self.section_combo.configure(state="disabled")
            self.set_status("Avvio in corso...")
            if self.on_start:
                self.on_start()
        else:
            self._running = False
            self.toggle_btn.configure(text="▶ Avvia", bg="#2d7d46")
            self._refresh_section_combo_state()
            self.set_status("Fermato")
            if self.on_stop:
                self.on_stop()

    def _refresh_section_combo_state(self) -> None:
        self.section_combo.configure(state="readonly" if self._section_options else "disabled")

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

    def set_section_options(self, options: list[tuple[str, str]], selected_id: str | None) -> None:
        """options: lista di (etichetta 'Notebook › Sezione', section_id)."""
        self.update_queue.put(("sections", (options, selected_id)))

    def get_selected_section_id(self) -> str | None:
        return self._section_options.get(self.section_var.get())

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
                    self._refresh_section_combo_state()
                elif kind == "sections":
                    self._apply_section_options(*payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _apply_section_options(
        self, options: list[tuple[str, str]], selected_id: str | None
    ) -> None:
        self._section_options = {label: sid for label, sid in options}
        labels = list(self._section_options.keys())
        if not labels:
            self.section_var.set("Nessuna sezione OneNote trovata")
            self.section_combo.configure(values=[], state="disabled")
            return

        self.section_combo.configure(values=labels)
        selected_label = next((label for label, sid in options if sid == selected_id), labels[0])
        self.section_var.set(selected_label)
        if not self._running:
            self.section_combo.configure(state="readonly")

    def _render_line(self, original: str, translation: str | None, language: str | None) -> None:
        self._append_text(self.orig_widget, original)
        if translation:
            self._append_text(self.trans_widget, translation)

    @staticmethod
    def _append_text(widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.insert("end", text.strip() + " ")

        char_count = len(widget.get("1.0", "end-1c"))
        if char_count > MAX_BOX_CHARS:
            widget.delete("1.0", f"1.0+{char_count - MAX_BOX_CHARS}c")

        widget.see("end")
        widget.configure(state="disabled")
