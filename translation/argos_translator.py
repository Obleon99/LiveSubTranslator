"""Traduzione verso l'italiano tramite Argos Translate.

Motore neurale open-source e completamente offline (stesso backend CTranslate2
usato da faster-whisper): nessuna chiave API, nessun testo inviato a terzi.
I pacchetti lingua vengono scaricati automaticamente al primo utilizzo di ogni
coppia di lingue e poi riusati da locale. A differenza di un traduttore basato
su LLM, non riceve contesto tra una frase e l'altra: ogni frase è tradotta in
isolamento, quindi la coerenza terminologica tra frasi consecutive e la resa
di modi di dire/gergo sono più deboli.
"""
from __future__ import annotations

import argostranslate.package
import argostranslate.translate

import config


class ArgosTranslator:
    def __init__(self, target_language: str | None = None):
        self.target_language = target_language or config.TARGET_LANGUAGE
        self._installed_pairs: set[tuple[str, str]] = set()

    def _ensure_package(self, from_code: str, to_code: str) -> None:
        pair = (from_code, to_code)
        if pair in self._installed_pairs:
            return

        installed_codes = {lang.code for lang in argostranslate.translate.get_installed_languages()}
        if from_code in installed_codes and to_code in installed_codes:
            self._installed_pairs.add(pair)
            return

        argostranslate.package.update_package_index()
        available_packages = argostranslate.package.get_available_packages()
        package = next(
            (p for p in available_packages if p.from_code == from_code and p.to_code == to_code),
            None,
        )
        if package is None:
            raise ValueError(f"Nessun pacchetto Argos Translate disponibile per {from_code} -> {to_code}")
        argostranslate.package.install_from_path(package.download())
        self._installed_pairs.add(pair)

    def translate(self, text: str, source_language: str | None = None) -> str:
        from_code = source_language or "en"
        to_code = self.target_language
        self._ensure_package(from_code, to_code)
        return argostranslate.translate.translate(text, from_code, to_code)
