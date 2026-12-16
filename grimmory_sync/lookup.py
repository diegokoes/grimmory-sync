import difflib
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse

from .web import request_json

OPENLIBRARY_URL = "https://openlibrary.org"
GOOGLEBOOKS_URL = "https://www.googleapis.com/books/v1"
MAX_SUBJECTS = 15
TITLE_SIMILARITY = 0.75

_throttle_lock = threading.Lock()
_last_request = 0.0


def throttled_get(url):
    """At most one request per second across all threads."""
    global _last_request
    with _throttle_lock:
        wait = 1.0 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
    return request_json("GET", url, timeout=20)


def normalize(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def same_book(title, author, found_title, found_authors):
    wanted = normalize(title.split(":")[0])
    found = normalize((found_title or "").split(":")[0])
    if not wanted or not found:
        return False
    similar = difflib.SequenceMatcher(None, wanted, found).ratio() >= TITLE_SIMILARITY
    if not similar and wanted not in found and found not in wanted:
        return False
    if author and found_authors:
        surname = normalize(author).split()[-1:]
        if surname and not any(surname[0] in normalize(a) for a in found_authors):
            return False
    return True


def found(subjects, description):
    return {"subjects": subjects, "description": description} if subjects or description else None


def openlibrary_work(key):
    work = throttled_get(f"{OPENLIBRARY_URL}{key}.json") or {}
    description = work.get("description") or ""
    if isinstance(description, dict):
        description = description.get("value", "")
    return (work.get("subjects") or [])[:MAX_SUBJECTS], description


def lookup_openlibrary(title, author, isbn):
    if isbn:
        try:
            edition = throttled_get(f"{OPENLIBRARY_URL}/isbn/{isbn}.json") or {}
            works = edition.get("works") or []
            if works:
                result = found(*openlibrary_work(works[0]["key"]))
                if result:
                    return result
        except urllib.error.HTTPError:
            pass
    query = {"title": title, "limit": 3, "fields": "key,title,author_name,subject"}
    if author:
        query["author"] = author
    answer = throttled_get(f"{OPENLIBRARY_URL}/search.json?{urllib.parse.urlencode(query)}")
    for doc in (answer or {}).get("docs") or []:
        if same_book(title, author, doc.get("title"), doc.get("author_name")):
            subjects, description = openlibrary_work(doc["key"]) if doc.get("key") else ([], "")
            return found(subjects or (doc.get("subject") or [])[:MAX_SUBJECTS], description)
    return None


def lookup_googlebooks(title, author, isbn):
    query = f"isbn:{isbn}" if isbn else f"intitle:{title}" + (f" inauthor:{author}" if author else "")
    answer = throttled_get(f"{GOOGLEBOOKS_URL}/volumes?"
                           f"{urllib.parse.urlencode({'q': query, 'maxResults': 3})}")
    for item in (answer or {}).get("items") or []:
        volume = item.get("volumeInfo") or {}
        if isbn or same_book(title, author, volume.get("title"), volume.get("authors")):
            return found(volume.get("categories") or [], volume.get("description") or "")
    return None


def lookup_online(title, author, isbn):
    """Returns subjects and description from the first source that knows the book, or None."""
    for source in (lookup_openlibrary, lookup_googlebooks):
        try:
            result = source(title, author, isbn)
        except Exception:
            continue
        if result:
            return result
    return None
