"""A small multinomial Naive Bayes model trained solely on fictional drill text."""

import re
from collections import Counter
from math import log

from .models import Classification

MODEL_VERSION = "mara-synthetic-nb-v1"
TRAINING_EXAMPLES = {
    "check_in": (
        "everyone is safe and accounted for",
        "we are okay at the meeting point",
        "family arrived safely all fine",
    ),
    "supplies": (
        "need bottled water and food supplies",
        "looking for drinking water and meals",
        "running low on food blankets batteries",
    ),
    "shelter": (
        "need temporary shelter tonight",
        "looking for a place to stay indoors",
        "request sleeping space at the shelter",
    ),
    "transport": (
        "need a ride to the meeting point",
        "request transport pickup bus",
        "road closed need a vehicle to leave",
    ),
    "health": (
        "need medical assistance for an injury",
        "request first aid for a hurt person",
        "need medication and medical supplies",
    ),
}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


WORD_COUNTS = {
    category: Counter(token for example in examples for token in _tokens(example))
    for category, examples in TRAINING_EXAMPLES.items()
}
VOCABULARY = set().union(*WORD_COUNTS.values())
STOP_WORDS = set("a all an and are at for is need on the to we".split())


def classify(message: str) -> Classification | None:
    tokens = [token for token in _tokens(message) if token in VOCABULARY and token not in STOP_WORDS]
    if len(set(tokens)) < 2:
        return None

    scores = {}
    for category, counts in WORD_COUNTS.items():
        denominator = counts.total() + len(VOCABULARY)
        scores[category] = sum(log((counts[token] + 1) / denominator) for token in tokens)
    (best, score), (_, runner_up), *_ = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if score - runner_up < log(2):
        return None
    return Classification(category=best, model_version=MODEL_VERSION)
