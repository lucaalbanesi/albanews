"""Scrittura delle schede con l'AI (Claude), con un ripiego senza AI."""
from __future__ import annotations

import json
import logging
import os
import re

from .models import Story

log = logging.getLogger(__name__)

SYSTEM = """Sei il redattore di AlbaNews, una rassegna stampa privata per due lettori, Luca e Alessandra:
professionisti che vogliono sapere i fatti rilevanti del giorno per poterne parlare con manager e dirigenti.

Regole:
- Scrivi in italiano, con parole tue. Non copiare frasi dalle fonti: al massimo singoli termini o una citazione
  tra virgolette di poche parole, solo se la frase esatta conta.
- Usa SOLO i fatti presenti nelle fonti. Non inventare numeri, nomi, date o dichiarazioni.
- Tono neutro e preciso. Se le fonti divergono su un punto, dillo in una frase.
- Le testate a pagamento compaiono solo con titolo e sommario: trattale come conferme che il fatto è rilevante.
- Rispondi solo con un oggetto JSON valido, senza testo prima o dopo."""

PROMPT = """Fonti sullo stesso fatto ({n} articoli da: {outlets}):

{sources}

Scrivi la scheda come JSON con queste chiavi:
- "titolo": titolo informativo, massimo 12 parole
- "sommario": una o due frasi, massimo 35 parole
- "testo": 150-250 parole: cosa è successo, i numeri chiave, chi lo dice, cosa succede ora. Paragrafi separati da \\n\\n
- "perche_conta": una frase sull'impatto (mercati, aziende, istituzioni, vita quotidiana)
- "spunto": una domanda o un collegamento da usare in una conversazione con un top manager, massimo 30 parole"""


def _sources_block(story: Story) -> str:
    parts = []
    for i, a in enumerate(story.articles[:8], 1):
        kind = "titolo e sommario (testata a pagamento)" if a.paywall else "fonte gratuita"
        block = f"[{i}] {a.outlet_name} — {kind} — {a.published:%d/%m %H:%M}\nTitolo: {a.title}\nSommario: {a.summary}"
        if a.fulltext:
            block += f"\nTesto: {a.fulltext}"
        parts.append(block)
    return "\n\n".join(parts)


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("Nessun JSON nella risposta")
    return json.loads(m.group(0))


def lead_article(story: Story):
    """L'articolo più rappresentativo: il titolo che condivide più parole con gli altri."""
    from .textutil import stems
    st = [stems(a.title) for a in story.articles]

    def key(i):
        shared = sum(len(st[i] & st[j]) for j in range(len(st)) if j != i)
        a = story.articles[i]
        return (shared, not a.paywall, a.published)
    return story.articles[max(range(len(st)), key=key)]


def fallback(story: Story) -> None:
    """Senza AI: titolo e sommari delle fonti gratuite, già pubblicati nei feed."""
    lead = lead_article(story)
    story.headline = lead.title
    story.teaser = lead.summary
    story.ai_written = False
    if story.reader_text:
        story.body = ""   # la pagina mostra l'articolo integrale della fonte gratuita
        return
    seen, paras = set(), []
    for a in story.articles:
        if a.summary and a.summary not in seen:
            seen.add(a.summary)
            paras.append(f"{a.outlet_name}: {a.summary}")
    story.body = "\n\n".join(paras[:4])
    story.ai_written = False


def write_story(story: Story, client, model: str) -> None:
    prompt = PROMPT.format(n=len(story.articles), outlets=", ".join(story.outlets), sources=_sources_block(story))
    for attempt in range(2):
        try:
            msg = client.messages.create(
                model=model, max_tokens=1200, system=SYSTEM,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            data = _parse_json(text)
            story.headline = data["titolo"].strip()
            story.teaser = data.get("sommario", "").strip()
            story.body = data.get("testo", "").strip()
            story.why_it_matters = data.get("perche_conta", "").strip()
            story.talking_point = data.get("spunto", "").strip()
            story.ai_written = True
            return
        except Exception as exc:
            log.warning("Scrittura AI fallita (tentativo %d) per %s: %s", attempt + 1, story.id, exc)
    fallback(story)


def write_all(stories: list[Story], model: str | None, use_ai: bool = True) -> None:
    client = None
    if use_ai and os.environ.get("ANTHROPIC_API_KEY"):
        import anthropic
        client = anthropic.Anthropic()
    for s in stories:
        if client and model:
            write_story(s, client, model)
        else:
            fallback(s)
