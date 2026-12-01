"""Raggruppa gli articoli che raccontano lo stesso fatto."""
from __future__ import annotations

import hashlib
import re
import math
from collections import Counter

from .models import Article, Story
from .textutil import clean, norm_title, stems

THRESHOLD = 0.30
MERGE_THRESHOLD = 0.40
TOPIC_BONUS = 0.18
RARE_SHARE = 0.02  # una parola è "rara" se compare in meno del 2% dei titoli (minimo 8)
_LABEL = re.compile(r"^([^,:.!?«“\"]{2,40})[,:]\s")


def topic_label(title: str) -> set[str]:
    """Radici dell'etichetta iniziale tipica dei titoli italiani ("Spagna, vince il PP")."""
    m = _LABEL.match(clean(title))
    if not m or len(m.group(1).split()) > 5:
        return set()
    return stems(m.group(1))



def dedupe(articles: list[Article]) -> list[Article]:
    seen, out = set(), []
    for a in sorted(articles, key=lambda a: a.published, reverse=True):
        key = (a.outlet, norm_title(a.title))
        if key in seen or a.url in seen:
            continue
        seen.add(key)
        seen.add(a.url)
        out.append(a)
    return out


def _vectors(articles: list[Article]) -> list[dict[str, float]]:
    title_stems = [stems(a.title) for a in articles]
    body_stems = [stems(a.summary) - t for a, t in zip(articles, title_stems)]
    df = Counter()
    for t, b in zip(title_stems, body_stems):
        df.update(t | b)
    n = len(articles) or 1
    idf = {w: math.log(1 + n / c) for w, c in df.items()}
    vecs = []
    for t, b in zip(title_stems, body_stems):
        v = {w: 1.6 * idf[w] for w in t}
        for w in b:
            v[w] = max(v.get(w, 0), 0.6 * idf[w])
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({w: x / norm for w, x in v.items()})
    return vecs


def similarity(v1: dict[str, float], v2: dict[str, float]) -> float:
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    return sum(x * v2.get(w, 0.0) for w, x in v1.items())


def _centroid(g: list[int], vecs: list[dict[str, float]]) -> dict[str, float]:
    c: dict[str, float] = {}
    for j in g:
        for w, x in vecs[j].items():
            c[w] = c.get(w, 0.0) + x
    norm = math.sqrt(sum(x * x for x in c.values())) or 1.0
    return {w: x / norm for w, x in c.items()}


def _merge_groups(groups, vecs, threshold):
    """Seconda passata: unisce gruppi i cui baricentri sono vicini (stesso fatto, titoli diversi)."""
    changed = True
    while changed:
        changed = False
        cents = [_centroid(g, vecs) for g in groups]
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                if len(groups[i]) + len(groups[j]) < 3:
                    continue  # per due articoli isolati basta la prima passata
                if similarity(cents[i], cents[j]) >= threshold:
                    groups[i] = groups[i] + groups[j]
                    del groups[j]
                    changed = True
                    break
            if changed:
                break
    return groups


def cluster(articles: list[Article], threshold: float = THRESHOLD,
            merge_threshold: float = MERGE_THRESHOLD) -> list[Story]:
    arts = dedupe(articles)
    vecs = _vectors(arts)
    n = len(arts) or 1
    df = Counter()
    tstems = [stems(a.title) for a in arts]
    for t in tstems:
        df.update(t)
    # il bonus del tema iniziale ("Spagna, ...") vale solo per parole rare: "Roma" o "Italia" non bastano
    rare_cut = max(8, int(n * RARE_SHARE))
    labels = [{w for w in topic_label(a.title) if df[w] <= rare_cut} for a in arts]

    groups: list[list[int]] = []
    sums: list[dict[str, float]] = []
    gstems: list[set[str]] = []
    for i in range(len(arts)):
        best, best_sim = None, threshold
        for g_idx in range(len(groups)):
            c = sums[g_idx]
            norm = math.sqrt(sum(x * x for x in c.values())) or 1.0
            sim = similarity(vecs[i], c) / norm
            if labels[i] & gstems[g_idx]:
                sim += TOPIC_BONUS
            if sim >= best_sim:
                best, best_sim = g_idx, sim
        if best is None:
            groups.append([i])
            sums.append(dict(vecs[i]))
            gstems.append(set(tstems[i]))
        else:
            groups[best].append(i)
            for w, x in vecs[i].items():
                sums[best][w] = sums[best].get(w, 0.0) + x
            gstems[best] |= tstems[i]

    groups = _merge_groups(groups, vecs, merge_threshold)

    stories = []
    for g in groups:
        members = [arts[i] for i in g]
        key = "|".join(sorted(a.url for a in members))
        sid = hashlib.sha1(key.encode()).hexdigest()[:10]
        stories.append(Story(id=sid, articles=members))
    return stories
