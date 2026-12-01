from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from albanews import enrich as enrich_mod
from albanews.cluster import cluster
from albanews.config import Config
from albanews.fetch import fetch_all
from albanews.models import Article, Story
from albanews.pipeline import run
from albanews.rank import build_stories, select_mattino, split_articles
from albanews.render import build_site
from albanews.write import write_story

FIX = Path(__file__).parent / "fixtures"
FEEDS = [
    {"outlet": "rainews", "url": str(FIX / "rainews.xml")},
    {"outlet": "ansa", "section": "economia", "url": str(FIX / "ansa_economia.xml")},
    {"outlet": "repubblica", "url": str(FIX / "repubblica.xml")},
]
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def cfg():
    c = Config.load()
    c.raw["editions"]["mattino"]["lookback_hours"] = 30
    return c


@pytest.fixture(scope="module")
def articles(cfg):
    arts, report = fetch_all(cfg, FEEDS)
    assert all(v.startswith("ok") for v in report.values())
    return arts


def _group_of(stories, needle):
    return next(s for s in stories if any(needle in a.title for a in s.articles))


def test_feed_parsing_reads_images_and_paywall(articles):
    rai = [a for a in articles if a.outlet == "rainews"]
    assert len(rai) == 40 and sum(bool(a.image) for a in rai) > 30
    rep = [a for a in articles if a.outlet == "repubblica"]
    assert all(a.paywall and not a.fulltext_allowed for a in rep)


def test_same_fact_from_different_outlets_is_grouped(cfg, articles):
    news, _ = split_articles(articles, cfg)
    stories = cluster(news)
    spain = _group_of(stories, "Partido Popular")
    assert {"RaiNews", "la Repubblica"} <= set(spain.outlets)
    assert len(spain.articles) >= 4
    infl = _group_of(stories, "inflazione si conferma")
    assert {"RaiNews", "ANSA"} <= set(infl.outlets)
    garlasco = _group_of(stories, "revisione della condanna di Stasi")
    assert "RaiNews" in garlasco.outlets
    # fatti diversi restano separati
    assert _group_of(stories, "Melania") is not spain
    assert _group_of(stories, "Eni firma") is not _group_of(stories, "accordo quadro su Stm")


def test_market_ticks_and_service_items_are_not_news(cfg, articles):
    news, ticks = split_articles(articles, cfg)
    titles = [a.title for a in news]
    assert not any(t.startswith("Borsa:") or "spread" in t.lower() for t in titles)
    assert not any("previsioni del tempo" in t.lower() or "sintesi della partita" in t for t in titles)
    assert any("spread" in a.title.lower() for a in ticks)


def test_selection_respects_size_and_quotas(cfg, articles):
    stories, markets = build_stories(articles, cfg, NOW, 30)
    picked = select_mattino(stories, cfg, 15)
    assert len(picked) == 15
    secs = [s.section for s in picked]
    assert secs.count("sport") <= 1 and secs.count("roma") <= 1
    assert secs.count("economia") >= 3
    assert len({s.id for s in picked}) == 15
    assert markets and all("label" in m for m in markets)


def test_paywalled_pages_are_never_opened(monkeypatch, articles):
    opened = []
    monkeypatch.setattr(enrich_mod.httpx, "get", lambda url, **kw: opened.append(url) or (_ for _ in ()).throw(RuntimeError("no net")))
    rep = [a for a in articles if a.outlet == "repubblica"][:2]
    free = [a for a in articles if a.outlet == "rainews"][:1]
    enrich_mod.enrich([Story(id="x", articles=rep + free)], fetch=True)
    assert opened == [free[0].url]


def _story():
    a = Article(outlet="ansa", outlet_name="ANSA", title="Istat, inflazione stabile al 5,5%", summary="Prezzi -0,3% sul mese",
                url="https://example.org/a", published=NOW)
    return Story(id="s1", articles=[a])


def test_ai_writing_fills_all_fields():
    reply = ('{"titolo": "Inflazione ferma al 5,5%", "sommario": "Stabile a novembre.", "testo": "Primo.\\n\\nSecondo.", '
             '"perche_conta": "Pesa sui tassi.", "spunto": "Quanto durerà?"}')
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        content=[SimpleNamespace(type="text", text="Ecco:\n" + reply)])))
    s = _story()
    write_story(s, client, "test-model")
    assert s.ai_written and s.headline == "Inflazione ferma al 5,5%" and s.talking_point == "Quanto durerà?"


def test_ai_failure_falls_back_to_feed_summaries():
    def boom(**kw):
        raise RuntimeError("api down")
    s = _story()
    write_story(s, SimpleNamespace(messages=SimpleNamespace(create=boom)), "m")
    assert not s.ai_written and s.headline.startswith("Istat") and "ANSA" in s.body


def test_end_to_end_morning_and_evening(tmp_path, cfg):
    data, site = tmp_path / "data", tmp_path / "site"
    m = run("mattino", cfg, now=NOW, feeds=FEEDS, use_ai=False, fetch_pages=False, data_dir=data)
    assert len(m["stories"]) == 15 and len(m["top"]) == 5
    cfg.raw["editions"]["sera"]["lookback_hours"] = 30
    e = run("sera", cfg, now=NOW + timedelta(hours=11), feeds=FEEDS, use_ai=False, fetch_pages=False, data_dir=data)
    morning_ids = {s["id"] for s in m["stories"]}
    assert not morning_ids & {s["id"] for s in e["stories"]}
    index = build_site(cfg, data_dir=data, site_dir=site)
    html = index.read_text(encoding="utf-8")
    assert "edizione della sera" in html and "Sei aggiornato" in html  # la home è l'ultima edizione
    morning_html = (site / "edizioni" / "2026-12-01-mattino.html").read_text(encoding="utf-8")
    assert "In primo piano" in morning_html and morning_html.count('class="story"') == 15


def test_catchup_shows_important_stories_from_last_48h():
    from albanews.render import catchup_for

    def story(i, outlets):
        return {"id": i, "outlets": outlets, "articles": []}
    old = {"edition": "mattino", "date": "2026-11-28", "generated_at": "2026-11-28T06:00:00+00:00",
           "top": ["vecchia"], "stories": [story("vecchia", ["ANSA"])]}
    morning = {"edition": "mattino", "date": "2026-12-01", "generated_at": "2026-12-01T06:00:00+00:00",
               "top": ["bce"], "stories": [story("bce", ["ANSA"]), story("spagna", ["ANSA", "RaiNews", "Repubblica"]),
                                           story("minore", ["ANSA"]), story("ripetuta", ["ANSA", "AGI", "BBC"])]}
    evening = {"edition": "sera", "date": "2026-12-01", "generated_at": "2026-12-01T18:00:00+00:00",
               "top": [], "stories": [story("ripetuta", ["ANSA"])]}
    ids = [s["id"] for s in catchup_for(evening, [evening, morning, old])]
    assert ids == ["bce", "spagna"]   # in primo piano o con 3+ testate; non le minori, non quelle già in pagina, non oltre 48 ore
    assert catchup_for(evening, [evening, morning, old])[0]["from_edition"] == "mattino del 1/12"


def test_page_tracks_reads_per_device_without_login(tmp_path, cfg):
    data, site = tmp_path / "data", tmp_path / "site"
    run("mattino", cfg, now=NOW, feeds=FEEDS, use_ai=False, fetch_pages=False, data_dir=data)
    run("sera", cfg, now=NOW + timedelta(hours=11), feeds=FEEDS, use_ai=False, fetch_pages=False, data_dir=data)
    html = build_site(cfg, data_dir=data, site_dir=site).read_text(encoding="utf-8")
    assert "Chi sei?" not in html and '"albanews.read"' in html and "aggiungi il tuo nome" in html
    assert 'id="catchup"' in html and "Ti sei perso" in html


def test_draft_then_texts_from_claude(tmp_path, cfg, monkeypatch):
    import json as _json
    from albanews import texts as T
    data, site = tmp_path / "data", tmp_path / "site"
    now = datetime.now(timezone.utc)
    res = run("mattino", cfg, now=now, feeds=FEEDS, use_ai=False, fetch_pages=False, data_dir=data)
    assert res["status"] == "draft"
    path = T.find_draft(data)
    assert path is not None and path.name.endswith("-mattino.json")
    dump = T.show_draft(path)
    assert dump.count("=== id=") == len(res["stories"]) and "SOLO TITOLO" in dump
    first = res["stories"][0]["id"]
    texts = {s["id"]: {"titolo": "Titolo " + s["id"], "sommario": "Sommario.", "testo": "Uno.\n\nDue.",
                       "perche_conta": "Conta.", "spunto": "Domanda?"} for s in res["stories"][1:]}
    problems = T.apply_texts(path, texts)
    assert problems == [f"{first}: testo mancante (resta l'articolo della fonte)"]
    d = _json.loads(path.read_text())
    assert d["status"] == "final" and T.find_draft(data) is None
    html = build_site(cfg, data_dir=data, site_dir=site).read_text(encoding="utf-8")
    assert "Spunto di conversazione" in html and f"Titolo {res['stories'][1]['id']}" in html


def test_without_ai_the_free_article_is_readable_in_app():
    from albanews.enrich import pick_reader_text
    from albanews.write import fallback
    free = Article(outlet="ansa", outlet_name="ANSA", title="Istat, inflazione al 5,5%", summary="Breve.",
                   url="https://example.org/a", published=NOW, fulltext="Primo paragrafo.\nSecondo paragrafo.")
    paid = Article(outlet="repubblica", outlet_name="la Repubblica", title="Inflazione al 5,5%", summary="",
                   url="https://example.org/b", published=NOW, paywall=True, fulltext_allowed=False, fulltext="NON USARE")
    s = Story(id="r", articles=[paid, free])
    pick_reader_text(s)
    fallback(s)
    assert s.reader_outlet == "ANSA" and s.reader_text == "Primo paragrafo.\n\nSecondo paragrafo."
    assert not s.ai_written


def test_full_texts_are_never_saved(tmp_path, cfg, monkeypatch):
    from albanews import texts as T
    long_text = "Frase di apertura dell'articolo. " * 60 + "FINALE DELL'ARTICOLO"

    def fake_enrich(stories, max_chars=0, fetch=True):
        for s in stories:
            for a in s.articles:
                if not a.paywall:
                    a.fulltext = long_text
    monkeypatch.setattr("albanews.pipeline.enrich", fake_enrich)
    data = tmp_path / "data"
    run("mattino", cfg, now=datetime.now(timezone.utc), feeds=FEEDS, use_ai=False, fetch_pages=False, data_dir=data)
    path = next(data.glob("*.json"))
    raw = path.read_text(encoding="utf-8")
    assert "FINALE DELL'ARTICOLO" not in raw and '"excerpt"' in raw       # solo l'estratto iniziale
    assert "Estratto: Frase di apertura" in T.show_draft(path)
    T.apply_texts(path, {})
    assert '"excerpt"' not in path.read_text(encoding="utf-8")           # dopo la scrittura viene cancellato
