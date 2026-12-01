"""Costruzione di un'edizione: raccolta → fatti → selezione → foto e testo → scrittura → salvataggio."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import ROOT, Config
from .enrich import enrich
from .fetch import fetch_all
from .models import Article, Story
from .rank import build_stories, order_for_page, select_mattino, select_sera, utcnow
from .write import write_all

log = logging.getLogger(__name__)

DATA_DIR = ROOT / "data" / "editions"


def edition_path(date_str: str, edition: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / f"{date_str}-{edition}.json"


def _load_morning_stories(path: Path) -> tuple[list[Story], datetime | None]:
    if not path.exists():
        return [], None
    d = json.loads(path.read_text(encoding="utf-8"))
    stories = []
    for s in d["stories"]:
        arts = [Article(**{**{k: v for k, v in a.items() if k != "excerpt"},
                           "published": datetime.fromisoformat(a["published"])}) for a in s["articles"]]
        stories.append(Story(id=s["id"], articles=arts, section=s["section"]))
    return stories, datetime.fromisoformat(d["generated_at"])


EXCERPT_CHARS = 400   # il repository è pubblico: delle fonti gratuite si salva solo un breve estratto


def trim_full_texts(d: dict) -> None:
    """Nessun testo integrale nel file dell'edizione: solo un estratto di poche frasi,
    che serve a scrivere la scheda e viene cancellato dopo (apply-texts)."""
    for s in d.get("stories", []):
        s.pop("reader_text", None)
        for a in s.get("articles", []):
            text = (a.pop("fulltext", None) or "").strip()
            if text:
                cut = text[:EXCERPT_CHARS]
                if len(text) > EXCERPT_CHARS:
                    cut = cut.rsplit(" ", 1)[0] + "…"
                a["excerpt"] = cut


def _dump_raw(articles: list[Article], path: Path) -> None:
    """Elenco completo dell'ultima raccolta (solo titoli e sommari): serve per tarare il raggruppamento."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"outlet": a.outlet, "title": a.title, "summary": a.summary[:400], "url": a.url,
             "published": a.published.isoformat(), "section": a.section, "categories": a.categories[:3]}
            for a in articles]
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def run(edition: str, cfg: Config | None = None, now: datetime | None = None, feeds: list[dict] | None = None,
        use_ai: bool = True, fetch_pages: bool = True, data_dir: Path = DATA_DIR) -> dict:
    cfg = cfg or Config.load()
    now = now or utcnow()
    tz = ZoneInfo(cfg.timezone)
    local = now.astimezone(tz)
    conf = cfg.edition(edition)

    articles, report = fetch_all(cfg, feeds)
    log.info("Articoli raccolti: %d", len(articles))
    if os.environ.get("ALBANEWS_RAW"):  # solo per tarare il raggruppamento in locale
        _dump_raw(articles, Path(os.environ["ALBANEWS_RAW"]))
    stories, markets = build_stories(articles, cfg, now, conf["lookback_hours"])

    if edition == "mattino":
        picked = select_mattino(stories, cfg, conf["size"])
    else:
        morning, morning_at = _load_morning_stories(edition_path(local.strftime("%Y-%m-%d"), "mattino", data_dir))
        since = morning_at or (now - timedelta(hours=conf["lookback_hours"]))
        picked = select_sera(stories, cfg, conf["size"], morning, since)

    enrich(picked, cfg.ai.get("max_fulltext_chars", 3500), fetch=fetch_pages)
    write_all(picked, cfg.ai.get("model"), use_ai=use_ai)
    top, by_section = order_for_page(picked, cfg, conf.get("primo_piano", 0))

    result = {
        "edition": edition,
        "status": "final" if picked and all(s.ai_written for s in picked) else "draft",
        "date": local.strftime("%Y-%m-%d"),
        "generated_at": now.isoformat(),
        "local_time": local.strftime("%H:%M"),
        "top": [s.id for s in top],
        "sections": {sec: [s.id for s in items] for sec, items in by_section.items()},
        "stories": [s.to_dict() for s in picked],
        "markets": markets,
        "stats": {"articles": len(articles), "facts": len(stories),
                  "feeds_ok": sum(v.startswith("ok") for v in report.values()), "feeds_total": len(report)},
        "feed_report": report,
    }
    trim_full_texts(result)
    data_dir.mkdir(parents=True, exist_ok=True)
    out = edition_path(result["date"], edition, data_dir)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("Edizione salvata in %s", out)
    return result
