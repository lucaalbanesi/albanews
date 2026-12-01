from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime


@dataclass
class Article:
    outlet: str            # chiave della testata (es. "ansa")
    outlet_name: str
    title: str
    summary: str
    url: str
    published: datetime
    section: str | None = None      # sezione nota dal feed, se c'è
    categories: list[str] = field(default_factory=list)
    image: str | None = None
    paywall: bool = False
    fulltext_allowed: bool = True
    fulltext: str | None = None


@dataclass
class Story:
    """Un fatto: un gruppo di articoli di testate diverse sullo stesso evento."""
    id: str
    articles: list[Article]
    section: str = "cronaca"
    score: float = 0.0
    # testo scritto per AlbaNews
    headline: str = ""
    teaser: str = ""
    body: str = ""
    why_it_matters: str = ""
    talking_point: str = ""
    ai_written: bool = False
    image: str | None = None
    image_credit: str | None = None
    # articolo integrale di una fonte gratuita, leggibile in app
    reader_text: str = ""
    reader_outlet: str | None = None

    @property
    def outlets(self) -> list[str]:
        seen: list[str] = []
        for a in self.articles:
            if a.outlet_name not in seen:
                seen.append(a.outlet_name)
        return seen

    @property
    def newest(self) -> datetime:
        return max(a.published for a in self.articles)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["outlets"] = self.outlets
        for a in d["articles"]:
            a["published"] = a["published"].isoformat()
        return d
