import tomllib
from dataclasses import dataclass
from pathlib import Path

CATEGORIES_FILE = Path(__file__).with_name("categories.toml")
UNSORTED = "Unsorted"
UNSORTED_ALIASES = ("none", "skip")


def is_unsorted(text):
    """'Unsorted', any prefix of it from 'un', 'none' or 'skip'."""
    text = text.strip().casefold()
    return text in UNSORTED_ALIASES or (len(text) >= 2 and UNSORTED.casefold().startswith(text))


def squash(text):
    return "".join(ch for ch in text.casefold() if ch.isalnum())


@dataclass(frozen=True)
class Category:
    name: str
    icon: str
    guide: str


class CategoryError(Exception):
    pass


class Categories:
    def __init__(self, items):
        self.items = list(items)
        self.names = [c.name for c in self.items]
        if not self.items:
            raise CategoryError("no categories defined")
        duplicates = {n for n in self.names if self.names.count(n) > 1}
        if duplicates:
            raise CategoryError(f"duplicate categories: {', '.join(sorted(duplicates))}")

    def __iter__(self):
        return iter(self.items)

    def guide(self):
        return "\n".join(f"- {c.name}: {c.guide}" for c in self.items)

    def exact(self, text):
        wanted = text.strip().casefold()
        return next((n for n in self.names if n.casefold() == wanted), None)

    def matches(self, text, exact=False):
        """Exact name, else every name starting with text, else every name containing it.
        Case and punctuation are ignored, so 'scifi' finds Sci-Fi."""
        found = self.exact(text)
        if found or exact:
            return [found] if found else []
        wanted = squash(text)
        if not wanted:
            return []
        return ([n for n in self.names if squash(n).startswith(wanted)]
                or [n for n in self.names if wanted in squash(n)])

    def resolve(self, text):
        found = self.matches(text)
        return found[0] if len(found) == 1 else None


def load_categories(path=CATEGORIES_FILE):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    try:
        return Categories(Category(c["name"], c.get("icon", "book"), c["guide"])
                          for c in data.get("category", []))
    except KeyError as missing:
        raise CategoryError(f"{path}: a category has no {missing}") from None
