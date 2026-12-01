"""Riga di comando di AlbaNews.

  python -m albanews run --edition mattino      crea l'edizione del mattino
  python -m albanews run --edition auto         sceglie l'edizione in base all'ora di Roma (per lo scheduler)
  python -m albanews build-site                 genera il sito in site/
  python -m albanews check-feeds                verifica che i feed rispondano
  python -m albanews find-draft                 percorso della bozza da completare (vuoto se nessuna)
  python -m albanews show-draft FILE            fonti della bozza, per scrivere le schede
  python -m albanews apply-texts FILE TESTI     inserisce le schede scritte e segna l'edizione come finale
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Config
from .fetch import fetch_all
from .pipeline import run
from .render import build_site
from .texts import apply_texts, find_draft, show_draft
from pathlib import Path
import json


def _auto_edition(cfg: Config, ahead_minutes: int = 0) -> str | None:
    from datetime import timedelta
    hour = (datetime.now(ZoneInfo(cfg.timezone)) + timedelta(minutes=ahead_minutes)).hour
    for name, conf in cfg.raw["editions"].items():
        if conf["hour"] == hour:
            return name
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="albanews")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--edition", default="auto", choices=["mattino", "sera", "auto"])
    r.add_argument("--no-ai", action="store_true", help="non usare Claude (sintesi dai sommari)")
    r.add_argument("--no-pages", action="store_true", help="non scaricare testo e foto dagli articoli")
    r.add_argument("--ahead", type=int, default=0, help="con auto: minuti di anticipo sull'ora dell'edizione")
    sub.add_parser("build-site")
    sub.add_parser("check-feeds")
    sub.add_parser("find-draft")
    sd = sub.add_parser("show-draft")
    sd.add_argument("file")
    at = sub.add_parser("apply-texts")
    at.add_argument("file")
    at.add_argument("texts")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    cfg = Config.load()

    if args.cmd == "run":
        edition = args.edition if args.edition != "auto" else _auto_edition(cfg, args.ahead)
        if not edition:
            print("Nessuna edizione prevista a quest'ora: niente da fare.")
            return 0
        res = run(edition, cfg, use_ai=not args.no_ai, fetch_pages=not args.no_pages)
        print(f"Edizione {edition} del {res['date']}: {len(res['stories'])} fatti "
              f"({res['stats']['feeds_ok']}/{res['stats']['feeds_total']} feed ok)")
        build_site(cfg)
        return 0
    if args.cmd == "find-draft":
        path = find_draft()
        print(path or "")
        return 0
    if args.cmd == "show-draft":
        print(show_draft(Path(args.file)))
        return 0
    if args.cmd == "apply-texts":
        texts = json.loads(Path(args.texts).read_text(encoding="utf-8"))
        problems = apply_texts(Path(args.file), texts)
        for p_ in problems:
            print("ATTENZIONE", p_)
        print(f"Edizione completata: {args.file}")
        return 0
    if args.cmd == "build-site":
        print(build_site(cfg))
        return 0
    if args.cmd == "check-feeds":
        _, report = fetch_all(cfg)
        bad = 0
        for url, status in report.items():
            print(f"{'OK ' if status.startswith('ok') else 'KO '} {status:<40} {url}")
            bad += not status.startswith("ok")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
