"""Normalizzazione del testo italiano per confrontare titoli."""
from __future__ import annotations

import html
import re
import unicodedata

STOPWORDS = set("""
a ad al allo alla ai agli alle anche ancora che chi ci con contro cosa così come da dal dallo dalla dai dagli dalle
dei degli delle del dello della di dopo e ed è era fa fra gli ha hanno ho i il in io la le lei li lo loro lui ma
mai ne nel nello nella nei negli nelle no non noi nostro o oggi ogni ora per perché più poi può quale quando quanto
quella quelle quello questa queste questo qui se sei senza si sia siamo sono sta su sua sue sui sul sullo sulla sugli
sulle suo suoi tra tutti tutto un una uno va via vi vuole già dice dicono detto nuovo nuova nuovi nuove anni anno
ieri domani prima ecco cosa casi caso fino oltre circa stato stati essere fare dell dall nell sull all quell
the of and to in for on with at by from is are was as after over new says
""".split())

_WORD = re.compile(r"[a-z0-9]+")


def clean(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def stems(text: str) -> set[str]:
    """Insieme di radici (prefisso di 5 lettere) delle parole significative."""
    t = _strip_accents(clean(text).lower().replace("’", "'"))
    t = re.sub(r"\b[a-z]{1,3}'", " ", t)  # l', dell', un'
    out = set()
    for w in _WORD.findall(t):
        if w in STOPWORDS or len(w) < 3:
            continue
        if w.isdigit() and len(w) < 4:
            continue
        out.add(w[:5])
    return out


def norm_title(title: str) -> str:
    return " ".join(sorted(stems(title)))
