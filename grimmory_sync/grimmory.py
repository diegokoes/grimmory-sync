import urllib.error
import urllib.parse

from .web import request_json

BATCH_LIMIT = 500
BULK_EDIT_LIMIT = 200


class GrimmoryError(Exception):
    pass


class GrimmoryClient:
    def __init__(self, settings):
        missing = settings.missing()
        if missing:
            raise GrimmoryError(f"missing settings: {', '.join(missing)}. "
                                "Set them in the config file or as environment variables.")
        self.url = settings.url
        self.user = settings.user
        self.password = settings.password
        self.token = None
        self.login()

    def login(self):
        try:
            answer = request_json("POST", f"{self.url}/api/v1/auth/login",
                                  {"username": self.user, "password": self.password})
        except urllib.error.HTTPError as error:
            raise GrimmoryError(f"login failed with HTTP {error.code}. Check the user and password.") from None
        except urllib.error.URLError as error:
            raise GrimmoryError(f"cannot reach Grimmory at {self.url}: {error.reason}") from None
        if not isinstance(answer, dict) or "accessToken" not in answer:
            raise GrimmoryError("the login answer has no accessToken. The API has changed.")
        self.token = answer["accessToken"]

    def call(self, method, path, body=None, timeout=120):
        try:
            return request_json(method, self.url + path, body, self.token, timeout)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                self.login()
                return request_json(method, self.url + path, body, self.token, timeout)
            if error.code == 403:
                raise GrimmoryError(f"{method} {path} is forbidden for {self.user}. "
                                    "Check the user's permissions.") from None
            raise

    def api_spec(self):
        return self.call("GET", "/api/openapi.json")

    def all_books(self):
        return self.call("GET", "/api/v1/books?withDescription=true&stripForListView=false",
                         timeout=600) or []

    def books_by_ids(self, book_ids):
        book_ids = sorted(set(book_ids))
        books = []
        for start in range(0, len(book_ids), BATCH_LIMIT):
            query = urllib.parse.urlencode({"ids": book_ids[start:start + BATCH_LIMIT]}, doseq=True)
            books += self.call("GET", f"/api/v1/books/batch?{query}") or []
        return books

    def add_tag(self, book_ids, tag):
        book_ids = sorted(book_ids)
        for start in range(0, len(book_ids), BULK_EDIT_LIMIT):
            self.call("PUT", "/api/v1/books/bulk-edit-metadata",
                      {"bookIds": book_ids[start:start + BULK_EDIT_LIMIT],
                       "tags": [tag], "mergeTags": True})

    def magic_shelves(self):
        return self.call("GET", "/api/magic-shelves") or []

    def save_magic_shelf(self, shelf):
        return self.call("POST", "/api/magic-shelves", shelf)
