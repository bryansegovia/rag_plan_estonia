"""Conservative, auditable normalization. No spelling or numerical corrections."""

import re
import unicodedata


def normalize_text(text):
    text = unicodedata.normalize("NFC", text).replace("\u00a0", " ")
    text = text.replace("\u00ad", "").replace("\u200b", "")
    return re.sub(r"\s+", " ", text).strip()


def clean_geometric_chars(chars):
    """Drop only whitespace glyphs with zero physical advance, not word spaces."""
    kept = [c for c in chars if not (c["text"].isspace() and c["x1"] - c["x0"] <= 0.01)]
    return kept, len(chars) - len(kept)


def sentence_parts(text):
    # Requires uppercase sentence start; decimals and most abbreviations stay intact.
    return re.split(r"(?<=[.!?])\s+(?=[¿¡A-ZÁÉÍÓÚÑ])", text)
