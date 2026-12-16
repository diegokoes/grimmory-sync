import concurrent.futures
import json
import re
import shutil
import subprocess
import threading

import anthropic

from .config import STATE_DIR
from .lookup import lookup_online
from .plan import PlanEntry, clean_label, count
from .web import request_json

MAX_TAGS = 3
DESCRIPTION_LIMIT = 1500
THIN_DESCRIPTION = 200
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClassifyError(Exception):
    pass


def answer_schema(categories):
    return {
        "type": "object",
        "properties": {
            "categories": {"type": "array", "items": {"type": "string", "enum": categories.names}},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "reason": {"type": "string"},
        },
        "required": ["categories", "confidence", "reason"],
        "additionalProperties": False,
    }


def system_prompt(categories):
    return (
        "You sort the books of a personal library into categories:\n"
        f"{categories.guide()}\n\n"
        f"Give every category that clearly applies, best fit first, at most {MAX_TAGS}. "
        "Most books have one. Give a second only when the book is clearly that too, "
        "for example a dystopian novel is Novel and Dystopia.\n"
        "If none fits, or you do not recognise the book and the details are too thin, "
        "give an empty list.\n"
        "Use your own knowledge of the book as well as the details. The online subjects "
        "come from a lookup and may be wrong.\n"
        "Give the reason as one short phrase, under 12 words."
    )


def user_prompt(details, note=None):
    text = f"Book:\n{json.dumps(details, ensure_ascii=False, indent=1)}"
    if note:
        text += f"\n\nThe owner reviewed your earlier answer and says: {note}"
    return text


def parse_answer(answer, categories):
    """Returns (tags, confidence, reason). A low-confidence answer gets no tags."""
    known = set(categories.names)
    tags = list(dict.fromkeys(t for t in answer.get("categories") or [] if t in known))[:MAX_TAGS]
    confidence = answer.get("confidence", "low")
    reason = " ".join((answer.get("reason") or "").split())
    if confidence == "low" and tags:
        reason = f"low confidence, guessed {', '.join(tags)}: {reason}"
        tags = []
    return tags, confidence, reason


class ClaudeClassifier:
    workers = 4

    def __init__(self, settings, categories):
        self.model = settings.claude_model
        self.effort = settings.claude_effort
        self.categories = categories
        self.client = anthropic.Anthropic()
        self.name = f"{self.model} ({self.effort})"

    def classify(self, details, note=None):
        response = self.client.messages.create(
            model=self.model,
            max_tokens=8000,
            system=system_prompt(self.categories),
            messages=[{"role": "user", "content": user_prompt(details, note)}],
            output_config={"effort": self.effort,
                           "format": {"type": "json_schema", "schema": answer_schema(self.categories)}},
            # A safety decline is retried on a fallback model instead of failing the book.
            extra_headers={"anthropic-beta": FALLBACK_BETA},
            extra_body={"fallbacks": "default"},
        )
        if response.stop_reason == "refusal":
            return [], "low", "the model declined this book"
        if response.stop_reason == "max_tokens":
            return [], "low", "the model ran out of tokens"
        text = next(block.text for block in response.content if block.type == "text")
        return parse_answer(json.loads(text), self.categories)


class OllamaClassifier:
    workers = 1

    def __init__(self, settings, categories):
        self.url = settings.ollama_url
        self.model = settings.ollama_model
        self.categories = categories
        self.name = self.model

    def classify(self, details, note=None):
        answer = request_json("POST", f"{self.url}/api/chat", {
            "model": self.model,
            "messages": [{"role": "system", "content": system_prompt(self.categories)},
                         {"role": "user", "content": user_prompt(details, note)}],
            "format": answer_schema(self.categories),
            "stream": False,
            "options": {"temperature": 0},
        }, timeout=300)
        return parse_answer(json.loads(answer["message"]["content"]), self.categories)


class ClaudeCodeClassifier:
    """Runs `claude -p`, so the requests count against the Claude subscription, not API credits."""
    workers = 3

    def __init__(self, settings, categories):
        self.command = shutil.which("claude")
        if not self.command:
            raise ClassifyError("the claude-code backend needs Claude Code: `claude` is not on PATH")
        self.model = settings.claude_model
        self.effort = settings.claude_effort
        self.categories = categories
        self.name = f"{self.model} ({self.effort}, Claude Code)"
        STATE_DIR.mkdir(parents=True, exist_ok=True)

    def classify(self, details, note=None):
        result = subprocess.run(
            [self.command, "-p", user_prompt(details, note),
             "--model", self.model, "--effort", self.effort,
             "--system-prompt", system_prompt(self.categories),
             "--json-schema", json.dumps(answer_schema(self.categories)),
             "--tools", "", "--strict-mcp-config", "--no-session-persistence",
             "--output-format", "json"],
            # The state folder has no CLAUDE.md for Claude Code to pick up.
            cwd=STATE_DIR, capture_output=True, text=True, timeout=300)
        try:
            output = json.loads(result.stdout)
        except ValueError:
            raise RuntimeError(f"claude exited with {result.returncode}: "
                               f"{(result.stderr or result.stdout).strip()[:200]}") from None
        if output.get("is_error") or "structured_output" not in output:
            raise RuntimeError(f"claude: {str(output.get('result') or output.get('subtype'))[:200]}")
        return parse_answer(output["structured_output"], self.categories)


BACKENDS = {"claude-code": ClaudeCodeClassifier, "claude": ClaudeClassifier, "ollama": OllamaClassifier}


def make_classifier(backend, settings, categories):
    return BACKENDS[backend](settings, categories)


def describe_book(book, lookup=True):
    """What the model sees about a book. Returns (details, looked_up)."""
    metadata = book.get("metadata") or {}
    title = metadata.get("title") or book.get("title") or ""
    authors = metadata.get("authors") or []
    description = re.sub(r"<[^>]+>", " ", metadata.get("description") or "")
    details = {
        "title": title,
        "subtitle": metadata.get("subtitle"),
        "authors": authors,
        "series": metadata.get("seriesName"),
        "publisher": metadata.get("publisher"),
        "genres": sorted(metadata.get("categories") or []),
        "description": " ".join(description.split())[:DESCRIPTION_LIMIT],
    }
    if not lookup or (len(details["description"]) >= THIN_DESCRIPTION and details["genres"]):
        return details, False
    isbn = metadata.get("isbn13") or metadata.get("isbn10") or ""
    online = lookup_online(title, authors[0] if authors else "", isbn)
    if not online:
        return details, False
    details["online_subjects"] = online["subjects"]
    if len(online["description"]) > len(details["description"]):
        details["description"] = " ".join(online["description"].split())[:DESCRIPTION_LIMIT]
    return details, True


def book_label(details):
    authors = ", ".join(details.get("authors") or [])
    return clean_label(f"{details['title']} ({authors})" if authors else details["title"])


def classify_books(classifier, books, lookup=True, note=None):
    """Classifies books in parallel. Returns plan entries in input order."""
    done = 0
    progress_lock = threading.Lock()

    def classify_one(book):
        nonlocal done
        details, looked_up = describe_book(book, lookup)
        try:
            tags, confidence, reason = classifier.classify(details, note)
        except Exception as error:
            tags, confidence, reason = [], "error", f"{type(error).__name__}: {error}"[:200]
        with progress_lock:
            done += 1
            print(f"\r  {done}/{len(books)}", end="", flush=True)
        return PlanEntry(int(book["id"]), book_label(details), tags, confidence,
                         clean_label(reason), looked_up)

    with concurrent.futures.ThreadPoolExecutor(max_workers=classifier.workers) as pool:
        entries = list(pool.map(classify_one, books))
    print()
    failed = [e for e in entries if e.confidence == "error"]
    if failed and len(failed) == len(entries):
        raise ClassifyError(f"every request failed. First error: {failed[0].reason}")
    if failed:
        print(f"  {count(len(failed), 'book')} failed and got no tags. First error: {failed[0].reason}")
    return entries
