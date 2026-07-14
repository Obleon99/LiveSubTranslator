"""Traduzione contestuale e idiomatica verso l'italiano tramite l'API Claude.

A differenza di un dizionario parola-per-parola, il modello riceve alcune frasi
di contesto precedenti per mantenere coerenza di tono e terminologia, ed è
istruito esplicitamente a rendere modi di dire e registro in modo naturale.
"""
from __future__ import annotations

from collections import deque

import anthropic

import config

SYSTEM_PROMPT = """Sei un traduttore professionista verso l'italiano, specializzato in sottotitoli live.
Traduci il TESTO DA TRADURRE in un italiano naturale, fluido e idiomatico — MAI parola per parola.
Usa il CONTESTO PRECEDENTE solo per capire tono e riferimenti e mantenere coerenza terminologica;
non tradurlo, è solo materiale di riferimento.

Regole:
- Rendi modi di dire, slang e riferimenti culturali con equivalenti italiani naturali, non traduzioni letterali.
- Mantieni il registro (informale/tecnico/gergale) dell'originale.
- Lascia invariati nomi propri e termini tecnici consolidati, se è quello che farebbe un traduttore professionista.
- Rispondi SOLO con la traduzione italiana, senza note, spiegazioni, prefissi o virgolette.
"""


class ClaudeTranslator:
    def __init__(self, model: str | None = None, context_size: int = 3):
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        self.model = model or config.TRANSLATION_MODEL
        self.context: deque[str] = deque(maxlen=context_size)

    def translate(self, text: str, source_language: str | None = None) -> str:
        context_block = "\n".join(self.context) if self.context else "(nessuno)"
        lang_hint = f" (lingua originale rilevata: {source_language})" if source_language else ""
        user_message = (
            f"CONTESTO PRECEDENTE (solo per riferimento, non tradurre):\n{context_block}\n\n"
            f"TESTO DA TRADURRE{lang_hint}:\n{text}"
        )

        response = self.client.messages.create(
            model=self.model,
            max_tokens=512,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        translation = "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        ).strip()

        self.context.append(text)
        return translation
