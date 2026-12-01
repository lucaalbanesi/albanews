"""Genera il sito statico delle edizioni."""
from __future__ import annotations

import copy
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import ROOT, Config
from .pipeline import DATA_DIR

SITE_DIR = ROOT / "docs"   # GitHub Pages pubblica la cartella docs/
TEMPLATES = Path(__file__).parent / "templates"

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]

CATCHUP_HOURS = 48     # per quanto una notizia importante non letta resta in "Ti sei perso"
CATCHUP_MIN_OUTLETS = 3
CATCHUP_MAX = 8


def data_lunga(date_str: str) -> str:
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{GIORNI[d.weekday()].capitalize()} {d.day} {MESI[d.month - 1]} {d.year}"


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    env.filters["data_lunga"] = data_lunga
    env.filters["paragraphs"] = lambda t: [p.strip() for p in (t or "").split("\n\n") if p.strip()]
    return env


def _ora(iso: str, tz: ZoneInfo) -> str:
    return datetime.fromisoformat(iso).astimezone(tz).strftime("%H:%M")


def _decorate(ed: dict, cfg: Config, tz: ZoneInfo) -> None:
    """Prepara i dati per la pagina PUBBLICA: mai testi integrali delle testate,
    solo le schede scritte da noi, sommari brevi dei feed e link alle fonti."""
    for s in ed["stories"]:
        s["ora"] = _ora(max(a["published"] for a in s["articles"]), tz)
        s["section_label"] = cfg.sections.get(s["section"], {}).get("label", s["section"])
        free = [a for a in s["articles"] if not a.get("paywall")]
        lead = next((a for a in free if a["outlet_name"] == s.get("reader_outlet")), free[0] if free else None)
        s["read_more"] = {"url": lead["url"], "outlet": lead["outlet_name"]} if lead else None
        seen, paras = set(), []
        for a in s["articles"]:
            summ = (a.get("summary") or "").strip()
            if summ and summ not in seen:
                seen.add(summ)
                cut = summ if len(summ) <= 280 else summ[:280].rsplit(" ", 1)[0] + "…"
                paras.append(f"{a['outlet_name']}: {cut}")
        s["feed_paras"] = paras[:4]
        s.pop("reader_text", None)
        for a in s["articles"]:
            a.pop("fulltext", None)
    for m in ed.get("markets", []):
        m["ora"] = _ora(m["published"], tz)


def is_important(story: dict, ed: dict) -> bool:
    return story["id"] in ed.get("top", []) or len(story.get("outlets", [])) >= CATCHUP_MIN_OUTLETS


def catchup_for(ed: dict, editions: list[dict]) -> list[dict]:
    """Notizie importanti delle edizioni delle ultime 48 ore prima di questa.
    La pagina mostra solo quelle che chi legge non ha ancora aperto."""
    at = datetime.fromisoformat(ed["generated_at"])
    current = {s["id"] for s in ed["stories"]}
    out, seen = [], set()
    for prev in editions:  # dalla più recente
        p_at = datetime.fromisoformat(prev["generated_at"])
        if not (at - timedelta(hours=CATCHUP_HOURS) <= p_at < at):
            continue
        for s in prev["stories"]:
            if s["id"] in current or s["id"] in seen or not is_important(s, prev):
                continue
            seen.add(s["id"])
            item = copy.deepcopy(s)
            item["from_edition"] = f"{prev['edition']} del {int(prev['date'][8:10])}/{int(prev['date'][5:7])}"
            out.append(item)
    return out[:CATCHUP_MAX]


def _context(ed: dict, editions: list[dict], cfg: Config) -> dict:
    by_id = {s["id"]: s for s in ed["stories"]}
    return dict(
        ed=ed,
        top=[by_id[i] for i in ed["top"]],
        sections=[(cfg.sections[sec]["label"], [by_id[i] for i in ids]) for sec, ids in ed["sections"].items()],
        catchup=catchup_for(ed, editions),
        archive=[{"date": e["date"], "edition": e["edition"]} for e in editions[:30]],
    )


def build_site(cfg: Config | None = None, data_dir: Path = DATA_DIR, site_dir: Path = SITE_DIR) -> Path:
    cfg = cfg or Config.load()
    tz = ZoneInfo(cfg.timezone)
    env = _env()
    editions = [json.loads(f.read_text(encoding="utf-8")) for f in data_dir.glob("*.json")]
    if not editions:
        raise SystemExit("Nessuna edizione da pubblicare: lancia prima 'python -m albanews run'.")
    editions.sort(key=lambda e: e["generated_at"], reverse=True)
    for ed in editions:
        _decorate(ed, cfg, tz)

    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "edizioni").mkdir(exist_ok=True)
    tpl = env.get_template("edition.html")
    for ed in editions:
        name = f"{ed['date']}-{ed['edition']}.html"
        (site_dir / "edizioni" / name).write_text(tpl.render(**_context(ed, editions, cfg), base="../"), encoding="utf-8")

    # la home è l'ultima edizione, con i percorsi relativi corretti
    home = tpl.render(**_context(editions[0], editions, cfg), base="")
    (site_dir / "index.html").write_text(home, encoding="utf-8")
    (site_dir / ".nojekyll").write_text("", encoding="utf-8")   # GitHub Pages: servi i file così come sono
    (site_dir / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    for static in ("manifest.webmanifest", "icon.svg", "icon-192.png", "icon-512.png", "apple-touch-icon.png", "sw.js"):
        shutil.copy(TEMPLATES / static, site_dir / static)
    return site_dir / "index.html"
