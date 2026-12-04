"""Text cleaning and SHA-256 fingerprinting for the ingestion pipeline."""
import hashlib
import re
import unicodedata


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"\s+", " ", text).strip()


def generate_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


if __name__ == "__main__":
    raw_text = "Google   Search\n\nuses crawlers.  "
    cleaned = clean_text(raw_text)
    content_hash = generate_hash(cleaned)

    assert clean_text(cleaned) == cleaned
    assert generate_hash(clean_text(" Google Search uses crawlers. ")) == content_hash
    assert generate_hash(cleaned + " Updated.") != content_hash
    assert len(content_hash) == 64

    print("Original:", repr(raw_text))
    print("Cleaned:", cleaned)
    print("SHA-256:", content_hash)
    print("Preprocessing checks passed.")
