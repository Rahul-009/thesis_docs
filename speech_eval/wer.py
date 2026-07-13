"""
Pure-Python word-level Word Error Rate (WER), no external dependency.
WER = (substitutions + deletions + insertions) / len(reference_words).
"""

import re


def normalize(text):
    text = text.lower().strip()
    text = re.sub(r"[^\w\s']", "", text)  # drop punctuation except apostrophes
    text = re.sub(r"\s+", " ", text)
    return text


def word_error_rate(reference, hypothesis):
    ref = normalize(reference).split()
    hyp = normalize(hypothesis).split()

    if not ref:
        return 0.0 if not hyp else 1.0

    # Standard Levenshtein edit distance at the word level.
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            d[i][j] = min(
                d[i - 1][j] + 1,      # deletion
                d[i][j - 1] + 1,      # insertion
                d[i - 1][j - 1] + cost,  # substitution
            )
    return d[n][m] / len(ref)
