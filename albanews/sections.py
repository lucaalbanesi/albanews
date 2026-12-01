"""Deduzione della sezione di un articolo o di un fatto."""
from __future__ import annotations

from collections import Counter

from .textutil import stems

# Categorie dei feed (minuscole, contenute) -> sezione
CATEGORY_MAP = [
    ("economia", "economia"), ("finanza", "economia"), ("inflazione", "economia"), ("lavoro", "economia"),
    ("borsa", "economia"), ("mercati", "economia"), ("imprese", "economia"),
    ("politica", "politica"), ("governo", "politica"), ("parlamento", "politica"),
    ("esteri", "esteri"), ("mondo", "esteri"), ("guerr", "esteri"), ("conflitt", "esteri"), ("europa", "esteri"),
    ("cronaca", "cronaca"), ("criminalit", "cronaca"), ("disastri", "cronaca"), ("terremoto", "cronaca"),
    ("giustizia", "cronaca"),
    ("scienz", "scienza"), ("salute", "scienza"), ("medicina", "scienza"), ("spazio", "scienza"),
    ("ambiente", "scienza"), ("clima", "scienza"),
    ("tech", "tecnologia"), ("tecnolog", "tecnologia"), ("digitale", "tecnologia"), ("intelligenza artificiale", "tecnologia"),
    ("cultura", "cultura"), ("musica", "cultura"), ("cinema", "cultura"), ("teatro", "cultura"), ("libri", "cultura"),
    ("arte", "cultura"), ("spettacol", "cultura"), ("musical", "cultura"), ("religion", "cultura"),
    ("sport", "sport"), ("calcio", "sport"), ("tennis", "sport"), ("atletica", "sport"), ("motori", "sport"),
    ("roma", "roma"), ("lazio", "roma"),
]

URL_MAP = [
    ("/economia", "economia"), ("/politica", "politica"), ("/esteri", "esteri"), ("/mondo", "esteri"),
    ("/cronaca", "cronaca"), ("/scienza", "scienza"), ("/salute", "scienza"), ("/tecnologia", "tecnologia"),
    ("/tech", "tecnologia"), ("/cultura", "cultura"), ("/spettacoli", "cultura"), ("/sport", "sport"),
    ("roma.repubblica", "roma"), ("roma.corriere", "roma"), ("/lazio/", "roma"), ("/roma/", "roma"),
]

# Parole chiave del titolo -> sezione (ultimo ripiego)
KEYWORDS = {
    "economia": "istat inflaz pil spread borsa banca banch bce manov fisco tasse impres aziend milia lavor salar pensi mutui prezz energ bolle",
    "politica": "gover melon schle conte parla senat camer minis premi parti elett refer legge decre opposi",
    "esteri": "trump putin ucrai russi israe gaza cina usa europ nato onu spagn franc germa casa bianc",
    "scienza": "scien ricer studi salut medic vacci tumor cancr spazi nasa clima ambie virus ospeda",
    "tecnologia": "intel artif tecno digit softw googl apple micro meta chip nvidi anthr opena cyber smart",
    "cultura": "film cinem music libro mostr teatr festi sanre scala opera arte museo",
    "sport": "calci serie campi parti gol tenni sinne formu motog atlet olimp davis",
}
_KW = {sec: set(words.split()) for sec, words in KEYWORDS.items()}


def section_from_categories(categories: list[str], url: str = "") -> str | None:
    for cat in categories:
        c = cat.lower()
        for needle, sec in CATEGORY_MAP:
            if needle in c:
                return sec
    u = url.lower()
    for needle, sec in URL_MAP:
        if needle in u:
            return sec
    return None


def section_from_text(text: str) -> str | None:
    s = stems(text)
    best, hits = None, 0
    for sec, kws in _KW.items():
        n = len(s & kws)
        if n > hits:
            best, hits = sec, n
    return best


def vote_section(known: list[str | None], text: str, default: str = "cronaca") -> str:
    counts = Counter(s for s in known if s)
    if counts:
        # "roma" vince solo se è l'unica indicazione: un fatto nazionale non diventa locale
        top = counts.most_common()
        for sec, _ in top:
            if sec != "roma" or len(top) == 1:
                return sec
    return section_from_text(text) or default
