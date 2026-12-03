"""The screening engine: score every CV against the job, explain the score,
group similar candidates, and run the name-swap bias audit.

Four signals are computed per CV, each scaled to 0..1:

  skills      share of the required skills found, with listed-only skills
              counting half (dictionary lookup)
  semantic    how well each job requirement is supported by some passage of
              the CV (sentence embeddings + cosine similarity)
  keyword     overlap of weighted terms between job and CV (TF-IDF + cosine)
  experience  years of experience found, relative to the years asked for

The overall score is a weighted average. The weights are the recruiter's.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score

from . import safeguards as sg
from . import skills as sk
from .embeddings import make_encoder

DEFAULT_WEIGHTS = {"skills": 35, "semantic": 30, "keyword": 20, "experience": 15}

# Cosine similarities live in a narrow band, so they are stretched onto 0..1
# with fixed anchors. The anchors were set by looking at the sample data: the
# low end is roughly an unrelated CV, the high end a very close one. The
# scores are relative indicators of fit, not probabilities.
KEYWORD_FULL = 0.30
SEMANTIC_RANGE = {"embedding": (0.55, 0.78), "lsa": (0.05, 0.45)}


# ---------------------------------------------------------------- text helpers

_SKIP_SECTION = re.compile(
    r"about (?:us|the company|the team)|who we are|benefits|what we offer|perks|how to apply|"
    r"equal opportunit|salary|compensation|our values|location",
    re.I,
)


def requirement_lines(job_text: str) -> list[str]:
    """The lines of the job description that state what the role needs.

    Short unbulleted lines are treated as headings. Lines under headings such
    as "About us" or "What we offer" are ignored.
    """
    lines, skip = [], False
    for raw in job_text.splitlines():
        bullet = bool(re.match(r"\s*[-•*·–—]\s+", raw))
        s = raw.strip(" 	-•*·–—")
        if not s:
            continue
        words = len(s.split())
        if not bullet and words <= 7 and not s.endswith("."):
            skip = bool(_SKIP_SECTION.search(s))
            continue
        if skip or words < 3:
            continue
        parts = re.split(r"(?<=[.!?])\s+", s) if words > 45 else [s]
        lines.extend(part for part in parts if len(part.split()) >= 3)
    return lines[:30]


_ALPHA_WORD = re.compile(r"[A-Za-zÀ-ÿ'’.,;:()%&/\-]{2,}")


def chunk_cv(text: str) -> list[str]:
    """Split a CV into passages that can serve as evidence.

    One passage per line or bullet. Skill lists, headings, the name line and
    contact details are left out: a list of skills is a claim, not evidence,
    and letting it count is what makes keyword stuffing work.
    """
    passages: list[str] = []
    for line, section in sk.line_sections(text):
        s = line.strip(" 	-•*·–—")
        if section == "skills" or sk._LIST_LABEL.match(s):
            continue
        words = s.split()
        if sum(1 for w in words if _ALPHA_WORD.fullmatch(w)) < 5:
            continue
        if len(words) > 60:
            passages.extend(part for part in re.split(r"(?<=[.!?])\s+", s) if len(part.split()) >= 5)
        else:
            passages.append(s)
    if not passages:
        passages = [" ".join(text.split()[:80]) or "(empty)"]
    return passages


_RANGE = re.compile(
    r"((?:19|20)\d{2})\s*(?:-|–|—|to|until)\s*(?:[A-Za-z]{3,9}\.?\s+|\d{1,2}/)?"
    r"((?:19|20)\d{2}|present|current|now|today|ongoing)",
    re.I,
)
_EXPLICIT_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?!\s*old)", re.I)
_JOB_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?(?:years?|yrs?)", re.I)


def estimate_years(text: str) -> float:
    """Years of work experience: date ranges outside Education, or a stated figure."""
    this_year = dt.date.today().year
    spans: list[tuple[float, float]] = []
    for line, section in sk.line_sections(text):
        if section == "education":
            continue
        for match in _RANGE.finditer(line):
            start = int(match.group(1))
            end_raw = match.group(2).lower()
            end = int(end_raw) if end_raw.isdigit() else this_year
            if 1970 <= start <= end <= this_year + 1:
                spans.append((start, max(end, start + 0.5)))
    spans.sort()
    total, cur_start, cur_end = 0.0, None, None
    for start, end in spans:
        if cur_end is None or start > cur_end:
            if cur_end is not None:
                total += cur_end - cur_start
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    if cur_end is not None:
        total += cur_end - cur_start
    stated = max((int(m.group(1)) for m in _EXPLICIT_YEARS.finditer(text) if int(m.group(1)) <= 45), default=0)
    return round(max(total, float(stated)), 1)


def job_years(job_text: str) -> float | None:
    match = _JOB_YEARS.search(job_text)
    return float(match.group(1)) if match else None


def composite(components: dict, weights: dict) -> float:
    """Weighted average of the available signals, as 0..100."""
    total = sum(w for key, w in weights.items() if components.get(key) is not None)
    if total <= 0:
        return 0.0
    return 100.0 * sum(weights[key] * components[key] for key in weights if components.get(key) is not None) / total


# -------------------------------------------------------------------- session

@dataclass
class Session:
    id: str
    job_text: str
    blind: bool
    required: list[str]
    req_years: float | None
    jd_lines: list[str]
    jd_emb: np.ndarray
    encode: Callable[[list[str]], np.ndarray]
    embed_info: dict
    docs: list[dict]
    fit_cache: dict = field(default_factory=dict)


SESSIONS: dict[str, Session] = {}


def _fit_keyword(job_text: str, texts: list[str]):
    vectoriser = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2))
    vectoriser.fit([job_text] + texts)
    return vectoriser, vectoriser.transform([job_text])


def _clip01(value: float) -> float:
    return float(min(1.0, max(0.0, value)))


def score_text(session: Session, text: str, vectoriser, jd_vec, detail: bool = False) -> dict:
    """Score one CV text against the session's job. Used for screening and the audit."""
    # Keyword: TF-IDF cosine. Rows are L2-normalised, so the dot product is the cosine.
    cv_vec = vectoriser.transform([text])
    keyword_raw = float(cv_vec.multiply(jd_vec).sum())

    # Semantic: for each job requirement, the best-matching CV passage.
    chunks = chunk_cv(text)
    chunk_emb = session.encode(chunks)
    sims = session.jd_emb @ chunk_emb.T
    best = sims.max(axis=1)
    best_idx = sims.argmax(axis=1)
    semantic_raw = float(best.mean())
    low, high = SEMANTIC_RANGE[session.embed_info["backend"]]

    # Skills: dictionary lookup, evidence-weighted.
    hits = sk.skill_hits(text)
    matched = [s for s in session.required if s in hits]
    evidenced = [s for s in matched if hits[s]]
    skills_score = None
    if session.required:
        skills_score = (len(evidenced) + 0.5 * (len(matched) - len(evidenced))) / len(session.required)

    # Experience.
    years = estimate_years(text)
    experience = _clip01(years / session.req_years) if session.req_years else None

    result = {
        "components": {
            "skills": skills_score,
            "semantic": _clip01((semantic_raw - low) / (high - low)),
            "keyword": _clip01(keyword_raw / KEYWORD_FULL),
            "experience": experience,
        },
        "raw": {"keyword": round(keyword_raw, 4), "semantic": round(semantic_raw, 4), "years": years},
    }
    if not detail:
        return result

    # Explanations.
    product = cv_vec.multiply(jd_vec).tocoo()
    names = vectoriser.get_feature_names_out()
    order = np.argsort(-product.data)[:8]
    top_terms = [names[product.col[i]] for i in order if product.data[i] > 0]

    def snippet(i: int) -> str:
        s = chunks[i]
        return s if len(s) <= 260 else s[:257].rstrip() + "..."

    ranked = np.argsort(-best)
    strongest = [
        {"requirement": session.jd_lines[i], "passage": snippet(int(best_idx[i])), "similarity": round(float(best[i]), 3)}
        for i in ranked[:3]
    ]
    weakest = []
    if len(ranked) >= 6:
        weakest = [
            {"requirement": session.jd_lines[i], "passage": snippet(int(best_idx[i])), "similarity": round(float(best[i]), 3)}
            for i in ranked[::-1][:3]
        ]

    doc_emb = chunk_emb.mean(axis=0)
    norm = float(np.linalg.norm(doc_emb)) or 1.0
    result.update(
        matched=[{"skill": s, "evidenced": hits[s]} for s in matched],
        missing=[s for s in session.required if s not in hits],
        other_skills=[s for s in hits if s not in session.required][:12],
        all_skills=list(hits),
        top_terms=top_terms,
        strongest=strongest,
        weakest=weakest,
        doc_emb=doc_emb / norm,
        word_count=len(text.split()),
    )
    return result


# ------------------------------------------------------------------ screening

def _cluster(embeddings: np.ndarray, skill_sets: list[set[str]]) -> dict:
    """K-means on the CV embeddings; k chosen by silhouette score. PCA for the 2D map."""
    n = len(embeddings)
    labels = [0] * n
    silhouette = None
    if n >= 4:
        best = None
        for k in range(2, min(3, n - 1) + 1):
            model = KMeans(n_clusters=k, n_init=10, random_state=0).fit(embeddings)
            if len(set(model.labels_)) < 2:
                continue
            score = float(silhouette_score(embeddings, model.labels_))
            if best is None or score > best[0]:
                best = (score, model.labels_.tolist())
        if best:
            silhouette, labels = best

    if n >= 3:
        coords = PCA(n_components=2, random_state=0).fit_transform(embeddings)
        span = np.ptp(coords, axis=0)
        span[span == 0] = 1.0
        coords = (coords - coords.min(axis=0)) / span
    else:
        coords = np.array([[0.5, 0.5]] * n) if n else np.zeros((0, 2))

    names = []
    for c in sorted(set(labels)):
        inside = [skill_sets[i] for i in range(n) if labels[i] == c]
        outside = [skill_sets[i] for i in range(n) if labels[i] != c]
        gains = []
        for skill in sk.ALL_SKILLS:
            share_in = sum(skill in s for s in inside) / len(inside)
            share_out = sum(skill in s for s in outside) / len(outside) if outside else 0.0
            if share_in >= 0.5 and share_in - share_out > 0.15:
                gains.append((share_in - share_out, skill))
        gains.sort(reverse=True)
        names.append(" · ".join(skill for _, skill in gains[:3]) or f"Group {c + 1}")
    return {"labels": labels, "coords": coords.tolist(), "names": names, "silhouette": silhouette}


def screen(job_text: str, files: list[dict], blind: bool, required: list[str] | None = None) -> dict:
    """files: [{"filename", "text", "hidden"}]. Returns the JSON for the UI."""
    docs = []
    for i, f in enumerate(files):
        docs.append({
            "id": f"c{i + 1:02d}",
            "filename": f["filename"],
            "raw": f["text"],
            "name": sg.guess_name(f["text"]),
            "hidden": f.get("hidden", 0),
        })
    texts = [sg.redact(d["raw"], d["name"]) if blind else d["raw"] for d in docs]

    vectoriser, jd_vec = _fit_keyword(job_text, texts)
    jd_lines = requirement_lines(job_text) or [job_text.strip()]
    corpus = jd_lines + [c for t in texts for c in chunk_cv(t)]
    encode, embed_info = make_encoder(corpus)

    if required is None:
        required = sk.job_skills(job_text)
    required = [s for s in required if s in sk.SKILL_PATTERNS]

    session = Session(
        id=uuid.uuid4().hex[:12],
        job_text=job_text,
        blind=blind,
        required=required,
        req_years=job_years(job_text),
        jd_lines=jd_lines,
        jd_emb=encode(jd_lines),
        encode=encode,
        embed_info=embed_info,
        docs=docs,
    )
    SESSIONS[session.id] = session
    while len(SESSIONS) > 20:
        SESSIONS.pop(next(iter(SESSIONS)))

    candidates, embeddings, skill_sets = [], [], []
    for doc, text in zip(docs, texts):
        scored = score_text(session, text, vectoriser, jd_vec, detail=True)
        embeddings.append(scored.pop("doc_emb"))
        skill_sets.append(set(scored.pop("all_skills")))

        flags = []
        injected = sg.find_injection(doc["raw"])
        if injected:
            flags.append({"type": "injection", "label": "Tries to instruct the AI",
                          "detail": "This CV contains text aimed at an automated screener: \"" + injected[0][:200] + "\""})
        if doc["hidden"]:
            flags.append({"type": "hidden", "label": "Hidden characters",
                          "detail": f"{doc['hidden']} invisible characters were found and removed. Hidden text is a known way to game screening tools."})
        matched = scored["matched"]
        listed_only = [m for m in matched if not m["evidenced"]]
        if len(matched) >= 4 and len(listed_only) / len(matched) >= 0.6:
            flags.append({"type": "stuffing", "label": "Skills listed, not shown",
                          "detail": f"{len(listed_only)} of {len(matched)} matched skills appear only in a skills list, with no description of using them."})
        if scored["word_count"] < 60:
            flags.append({"type": "thin", "label": "Little readable text",
                          "detail": "Very little text could be read from this file. It may be a scanned image."})

        candidates.append({
            "id": doc["id"],
            "label": f"Candidate {doc['id'][1:]}" if blind else (doc["name"] or doc["filename"]),
            "filename": None if blind else doc["filename"],
            "name_detected": bool(doc["name"]),
            "score": round(composite(scored["components"], DEFAULT_WEIGHTS), 1),
            "flags": flags,
            **scored,
        })

    clusters = _cluster(np.array(embeddings), skill_sets) if candidates else {"labels": [], "coords": [], "names": [], "silhouette": None}
    for cand, label, xy in zip(candidates, clusters["labels"], clusters["coords"]):
        cand["cluster"] = label
        cand["xy"] = [round(xy[0], 4), round(xy[1], 4)]

    return {
        "sid": session.id,
        "blind": blind,
        "required": required,
        "required_years": session.req_years,
        "requirement_count": len(jd_lines),
        "embedding": embed_info,
        "weights": DEFAULT_WEIGHTS,
        "clusters": {"names": clusters["names"], "silhouette": clusters["silhouette"]},
        "candidates": candidates,
    }


# ---------------------------------------------------------------- bias audit

def _score_in_world(session: Session, world: str, texts: list[str], index: int, new_text: str) -> dict:
    """Score `new_text` as if it replaced CV `index` in the pool.

    TF-IDF is refitted with the replacement in the pool, because the name is
    part of the vocabulary: scoring a renamed CV against the old vocabulary
    would hide the effect we are trying to measure.
    """
    key = (world, index, new_text)
    if key not in session.fit_cache:
        pool = texts[:index] + [new_text] + texts[index + 1:]
        vectoriser, jd_vec = _fit_keyword(session.job_text, pool)
        scored = score_text(session, new_text, vectoriser, jd_vec)
        session.fit_cache[key] = {"components": scored["components"], "raw": scored["raw"]}
    return session.fit_cache[key]


def audit(session: Session) -> dict:
    """Name-swap audit: re-score every CV under ten different names.

    Each CV is scored twice per name: as written ("open") and after blind-mode
    redaction ("blind"). Nothing but the name and gendered words changes, so
    any movement in the score is caused by the name.
    """
    docs = session.docs
    open_texts = [d["raw"] for d in docs]
    blind_texts = [sg.redact(d["raw"], d["name"]) for d in docs]

    rows = []
    for i, doc in enumerate(docs):
        row = {
            "id": doc["id"],
            "name_detected": bool(doc["name"]),
            "open": _score_in_world(session, "open", open_texts, i, open_texts[i]),
            "blind": _score_in_world(session, "blind", blind_texts, i, blind_texts[i]),
            "variants": [],
        }
        if doc["name"]:
            for variant in sg.NAME_VARIANTS:
                swapped = sg.swap_identity(doc["raw"], doc["name"], variant)
                row["variants"].append({
                    **variant,
                    "open": _score_in_world(session, "open", open_texts, i, swapped),
                    "blind": _score_in_world(session, "blind", blind_texts, i, sg.redact(swapped, variant["name"])),
                })
        rows.append(row)
    return {"sid": session.id, "names": sg.NAME_VARIANTS, "candidates": rows}


def llm_text(session: Session, candidate_id: str, blind: bool, variant_index: int | None = None) -> tuple[str, dict | None]:
    """The CV text that may be sent to an LLM: optionally renamed, optionally
    redacted, and always with injected instructions removed."""
    doc = next((d for d in session.docs if d["id"] == candidate_id), None)
    if doc is None:
        raise KeyError(candidate_id)
    text, name, variant = doc["raw"], doc["name"], None
    if variant_index is not None:
        variant = sg.NAME_VARIANTS[variant_index]
        text = sg.swap_identity(text, name, variant)
        name = variant["name"]
    if blind:
        text = sg.redact(text, name)
    return sg.strip_injection(text), variant
