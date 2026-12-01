"""Scambio dei testi con l'attività pianificata su Claude.

show-draft  stampa le fonti di ogni notizia della bozza, in forma compatta, per scrivere le schede.
apply-texts inserisce le schede scritte (JSON) nell'edizione e la segna come finale.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .pipeline import DATA_DIR

FIELDS = {"titolo": 14, "sommario": 45, "testo": 320, "perche_conta": 45, "spunto": 40}  # parole massime
SOURCE_CHARS = 1800
SUMMARY_CHARS = 500
MAX_FULLTEXTS = 4   # estratti per notizia


def find_draft(data_dir: Path = DATA_DIR, max_age_hours: float = 6) -> Path | None:
    """La bozza più recente non ancora completata, generata nelle ultime ore."""
    now = datetime.now(timezone.utc)
    best = None
    for f in data_dir.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("status") != "draft":
            continue
        at = datetime.fromisoformat(d["generated_at"])
        if now - at > timedelta(hours=max_age_hours):
            continue
        if best is None or at > best[0]:
            best = (at, f)
    return best[1] if best else None


def show_draft(path: Path) -> str:
    d = json.loads(path.read_text(encoding="utf-8"))
    out = [f"EDIZIONE {d['edition']} del {d['date']} — {len(d['stories'])} notizie. "
           f"Scrivi un JSON {{id: {{{', '.join(FIELDS)}}}}} con una voce per ogni id."]
    for s in d["stories"]:
        out.append(f"\n=== id={s['id']} · sezione={s['section']} · testate={', '.join(s['outlets'])}")
        texts_shown = 0
        for a in s["articles"][:6]:
            kind = "SOLO TITOLO (a pagamento)" if a["paywall"] else "gratuita"
            out.append(f"- [{a['outlet_name']} · {kind} · {a['published'][:16]}] {a['title']}")
            if a.get("summary"):
                out.append(f"  Sommario: {a['summary'][:SUMMARY_CHARS]}")
            text = a.get("excerpt") or a.get("fulltext")
            if text and not a["paywall"] and texts_shown < MAX_FULLTEXTS:
                out.append(f"  Estratto: {text[:SOURCE_CHARS]}")
                texts_shown += 1
    return "\n".join(out)


def apply_texts(path: Path, texts: dict) -> list[str]:
    """Applica i testi; ritorna l'elenco dei problemi (vuoto = tutto bene)."""
    d = json.loads(path.read_text(encoding="utf-8"))
    problems = []
    for s in d["stories"]:
        t = texts.get(s["id"])
        if not t:
            problems.append(f"{s['id']}: testo mancante (resta l'articolo della fonte)")
            continue
        missing = [k for k in FIELDS if not str(t.get(k, "")).strip()]
        if missing:
            problems.append(f"{s['id']}: campi mancanti {missing}")
            continue
        for k, limit in FIELDS.items():
            if len(str(t[k]).split()) > limit * 1.3:
                problems.append(f"{s['id']}: '{k}' troppo lungo")
        s.update(headline=t["titolo"].strip(), teaser=t["sommario"].strip(), body=t["testo"].strip(),
                 why_it_matters=t["perche_conta"].strip(), talking_point=t["spunto"].strip(), ai_written=True)
    for s in d["stories"]:          # i testi cifrati non servono più: file più leggeri
        for a in s["articles"]:
            a.pop("excerpt", None)
            a.pop("fulltext", None)
    d["status"] = "final"
    d["written_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return problems
