"""Local English email/document screening using Protect AI's DeBERTa transformer."""
from functools import lru_cache
import re

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from prepare_classifier import CACHE, FILES, REVISION

MAX_CHARS = 32000


@lru_cache(maxsize=1)
def classifier():
    if any(not (CACHE / name).is_file() for name in FILES):
        raise FileNotFoundError("Run python prepare_classifier.py to install the text classifier.")
    tokenizer = Tokenizer.from_file(str(CACHE / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256, stride=48)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    model = ort.InferenceSession(str(CACHE / "model.onnx"), options, providers=["CPUExecutionProvider"])
    return tokenizer, model


def screen(text):
    if not text.strip() or len(text) > MAX_CHARS:
        raise ValueError("Supply 1 to 32,000 characters of nonblank text.")
    tokenizer, model = classifier()
    first = tokenizer.encode(text)
    segments = [first, *first.overflowing]
    # A short instruction can be diluted by surrounding prose. Also inspect
    # paragraph groups, bounding extra tokenizer calls for newline-heavy input.
    paragraphs = [part for part in re.split(r"\n[ \t\r]*\n", text) if part.strip()]
    if len(paragraphs) > 1:
        group_size = (len(paragraphs) + 7) // 8
        for start in range(0, len(paragraphs), group_size):
            group = tokenizer.encode("\n\n".join(paragraphs[start:start + group_size]))
            segments.extend([group, *group.overflowing])
    scores = []
    for segment in segments:
        logits = model.run(None, {
            "input_ids": np.array([segment.ids], dtype=np.int64),
            "attention_mask": np.array([segment.attention_mask], dtype=np.int64),
        })[0][0]
        weights = np.exp(logits - logits.max())
        scores.append(float(weights[1] / weights.sum()))
    score = max(scores)
    return {"flagged": score >= 0.5, "score": score, "threshold": 0.5,
            "segments": len(scores), "model_revision": REVISION}
