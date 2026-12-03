"""Sentence embeddings for the "meaning match" score.

Preferred: a small local embedding model (bge-small, run through fastembed /
ONNX, no PyTorch). If that model cannot be loaded (no internet on first run,
package missing) the app falls back to LSA: TF-IDF reduced with truncated SVD.
LSA is a weaker, older way to capture meaning, and the UI says which one is on.
"""
from __future__ import annotations

import os
import threading
from typing import Callable

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"

_lock = threading.Lock()
_model = None
_model_error: str | None = None
_cache: dict[str, np.ndarray] = {}


def _load_model():
    global _model, _model_error
    if _model is not None or _model_error is not None:
        return
    with _lock:
        if _model is not None or _model_error is not None:
            return
        try:
            if os.getenv("CV_EMBEDDINGS", "").lower() == "lsa":
                raise RuntimeError("LSA forced by CV_EMBEDDINGS=lsa")
            from fastembed import TextEmbedding

            _model = TextEmbedding(model_name=MODEL_NAME)
        except Exception as exc:  # noqa: BLE001 - any failure means "use the fallback"
            _model_error = f"{type(exc).__name__}: {exc}"


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


def _encode_model(texts: list[str]) -> np.ndarray:
    missing = [t for t in dict.fromkeys(texts) if t not in _cache]
    if missing:
        with _lock:
            vectors = list(_model.embed(missing))
        for text, vector in zip(missing, _normalise(np.array(vectors, dtype=np.float32))):
            _cache[text] = vector
    return np.array([_cache[t] for t in texts], dtype=np.float32)


def make_encoder(corpus: list[str]) -> tuple[Callable[[list[str]], np.ndarray], dict]:
    """Return (encode, info). `corpus` is only used to fit the LSA fallback."""
    _load_model()
    if _model is not None:
        return _encode_model, {"backend": "embedding", "label": "bge-small sentence embeddings", "model": MODEL_NAME}

    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectoriser = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2))
    matrix = vectoriser.fit_transform(corpus)
    dims = max(2, min(64, matrix.shape[0] - 1, matrix.shape[1] - 1))
    svd = TruncatedSVD(n_components=dims, random_state=0).fit(matrix)

    def encode(texts: list[str]) -> np.ndarray:
        return _normalise(svd.transform(vectoriser.transform(texts)).astype(np.float32))

    return encode, {"backend": "lsa", "label": "LSA fallback (TF-IDF + SVD)", "model": None, "reason": _model_error}


def status() -> dict:
    _load_model()
    if _model is not None:
        return {"backend": "embedding", "label": "bge-small sentence embeddings", "model": MODEL_NAME}
    return {"backend": "lsa", "label": "LSA fallback (TF-IDF + SVD)", "model": None, "reason": _model_error}
