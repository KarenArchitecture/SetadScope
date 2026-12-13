"""Persian-aware, deterministic keyword matching with OR semantics."""
import re
import unicodedata

MATCHER_VERSION = 2

KEYWORDS = (
    "تراورس", "صنوبر", "درخت", "درختان", "جنگل", "چوب", "چوب آلات",
    "اشجار", "برگ", "نهال", "منابع طبیعی", "پروانه قطع",
)
_TRANSLATION = str.maketrans({"ي":"ی","ى":"ی","ك":"ک","ة":"ه","ۀ":"ه","أ":"ا","إ":"ا","ٱ":"ا"})
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_SPACES = re.compile(r"\s+")

def normalize_fa(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).translate(_TRANSLATION)
    text = _ZERO_WIDTH.sub(" ", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return _SPACES.sub(" ", text).strip().casefold()

_PERSIAN_SUFFIXES = ("هایی", "های", "ها", "انی", "ان", "ات", "ی")


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    normalized = normalize_fa(keyword)
    # A single word such as جنگل should also match جنگلی. Phrase keywords retain
    # exact phrase semantics, while word boundaries prevent unrelated substrings.
    suffix_pattern = ""
    if normalized and " " not in normalized:
        suffixes = "|".join(re.escape(suffix) for suffix in _PERSIAN_SUFFIXES)
        suffix_pattern = rf"(?:{suffixes})?"
    return re.compile(r"(?<!\w)" + re.escape(normalized) + suffix_pattern + r"(?!\w)")


def matched_keywords(*texts: object, keywords: tuple[str, ...] | list[str] | None = None) -> list[str]:
    text = normalize_fa(" ".join(str(v or "") for v in texts))
    configured = KEYWORDS if keywords is None else keywords
    return [word for word in configured if _keyword_pattern(word).search(text)]
