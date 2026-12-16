import datetime
from dataclasses import dataclass, field

from .categories import UNSORTED, is_unsorted

FIELD_SEPARATOR = " | "
LOOKED_UP = "looked up"
MODEL_PREFIX = "# model: "


@dataclass
class PlanEntry:
    book_id: int
    label: str
    tags: list = field(default_factory=list)
    confidence: str = "?"
    reason: str = ""
    looked_up: bool = False


class PlanError(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


def clean_label(text):
    return text.replace("|", "/").replace("\n", " ").strip()


def grouped(entries, categories):
    """Entries grouped by their first tag, in category order, with Unsorted last."""
    groups = {}
    for entry in entries:
        groups.setdefault(entry.tags[0] if entry.tags else UNSORTED, []).append(entry)
    order = [n for n in categories.names if n in groups] + ([UNSORTED] if UNSORTED in groups else [])
    return [(name, sorted(groups[name], key=lambda e: e.label.casefold())) for name in order]


def render_line(entry):
    flags = entry.confidence + (f", {LOOKED_UP}" if entry.looked_up else "")
    return FIELD_SEPARATOR.join([f"{entry.book_id:>6}", ", ".join(entry.tags), entry.label,
                                 flags, entry.reason]).rstrip()


def render_plan(entries, categories):
    lines = []
    for name, group in grouped(entries, categories):
        lines.append(f"== {name} ({len(group)}) ==")
        lines += [render_line(entry) for entry in group]
        lines.append("")
    return "\n".join(lines)


def plan_header(model_name, categories):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return "\n".join([
        f"# Grimmory tag plan, {now}",
        f"{MODEL_PREFIX}{model_name}",
        "#",
        "# Nothing is saved to Grimmory until you apply this plan.",
        "# Each line is: book id | tags | title (authors) | confidence | reason",
        "# Edit the tags field to change a book. Leave it empty to add no tag.",
        "# Headings and lines starting with # are ignored.",
        f"# Categories: {', '.join(categories.names)}",
        "",
    ])


def save_plan(path, entries, categories, model_name):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(plan_header(model_name, categories) + "\n"
                    + render_plan(entries, categories) + "\n", encoding="utf-8")


def parse_tags(text, categories, exact=False):
    """Splits "Novel, Dystopia" into category names. Returns (tags, problem)."""
    tags = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        found = categories.matches(part, exact)
        if not found and is_unsorted(part):
            continue
        if len(found) != 1:
            return None, (f"'{part}' matches {' and '.join(found)}" if found
                          else f"no category matches '{part}'")
        tags.append(found[0])
    return list(dict.fromkeys(tags)), None


def parse_plan(text, categories):
    """Returns (entries, model_name). Raises PlanError with every problem found."""
    entries, problems, seen, model_name = [], [], set(), "?"
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith(MODEL_PREFIX):
            model_name = line[len(MODEL_PREFIX):].strip()
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "==")):
            continue
        fields = [f.strip() for f in line.split("|", 4)]
        if len(fields) < 3 or not fields[0].isdigit():
            problems.append(f"line {number}: expected 'book id | tags | title ...'")
            continue
        book_id = int(fields[0])
        if book_id in seen:
            problems.append(f"line {number}: book {book_id} appears twice")
            continue
        seen.add(book_id)
        tags, problem = parse_tags(fields[1], categories, exact=True)
        if problem:
            problems.append(f"line {number}: {problem}")
            continue
        flags = [f.strip() for f in fields[3].split(",")] if len(fields) > 3 else ["?"]
        entries.append(PlanEntry(book_id, fields[2], tags, flags[0] or "?",
                                 fields[4] if len(fields) > 4 else "", LOOKED_UP in flags))
    if problems:
        raise PlanError(problems)
    return entries, model_name


def load_plan(path, categories):
    if not path.exists():
        raise PlanError([f"no plan file at {path}. Run the plan command first."])
    return parse_plan(path.read_text(encoding="utf-8"), categories)


def count(number, noun):
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def tag_counts(entries):
    """Returns (books with tags, tags in total)."""
    tagged = [e for e in entries if e.tags]
    return len(tagged), sum(len(e.tags) for e in tagged)
