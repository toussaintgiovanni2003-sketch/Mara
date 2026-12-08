"""Export the Python model counts for use by the standalone Android practice build."""

import json

from mara.classifier import MODEL_VERSION, STOP_WORDS, VOCABULARY, WORD_COUNTS

labels = {
    "check_in": "Check-in",
    "health": "Health",
    "shelter": "Shelter",
    "supplies": "Supplies",
    "transport": "Transport",
}

print(json.dumps({
    "version": MODEL_VERSION,
    "stop_words": sorted(STOP_WORDS),
    "vocabulary": sorted(VOCABULARY),
    "categories": {
        category: {"counts": counts, "total": counts.total(), "label": labels[category]}
        for category, counts in WORD_COUNTS.items()
    },
}, sort_keys=True))
