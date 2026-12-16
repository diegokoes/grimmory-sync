import datetime
import json

REQUIRED_OPERATIONS = {
    ("post", "/api/v1/auth/login"): [],
    ("get", "/api/v1/books"): ["withDescription", "stripForListView"],
    ("get", "/api/v1/books/batch"): ["ids"],
    ("put", "/api/v1/books/bulk-edit-metadata"): [],
    ("get", "/api/magic-shelves"): [],
    ("post", "/api/magic-shelves"): [],
}
REQUIRED_FIELDS = {
    "AccessTokenDto": ["accessToken"],
    "BulkMetadataUpdateRequest": ["bookIds", "tags", "mergeTags"],
    "Book": ["id", "title", "metadata", "libraryId", "libraryName"],
    "BookMetadata": ["title", "subtitle", "authors", "description", "categories", "tags",
                     "seriesName", "publisher", "isbn13", "isbn10", "tagsLocked"],
    "MagicShelf": ["id", "name", "filterJson", "icon", "iconType", "isPublic"],
}


def schema_properties(spec, name, seen=None):
    seen = seen if seen is not None else set()
    if name in seen:
        return set()
    seen.add(name)
    schema = spec.get("components", {}).get("schemas", {}).get(name) or {}
    properties = set(schema.get("properties") or {})
    for part in schema.get("allOf") or []:
        properties |= set(part.get("properties") or {})
        if "$ref" in part:
            properties |= schema_properties(spec, part["$ref"].rsplit("/", 1)[-1], seen)
    return properties


def find_problems(spec):
    problems = []
    paths = spec.get("paths") or {}
    for (method, path), parameters in REQUIRED_OPERATIONS.items():
        operation = (paths.get(path) or {}).get(method)
        if operation is None:
            problems.append(f"{method.upper()} {path} is gone")
            continue
        present = {p.get("name") for p in operation.get("parameters") or []}
        problems += [f"{method.upper()} {path} has no '{p}' parameter"
                     for p in parameters if p not in present]
    for schema, names in REQUIRED_FIELDS.items():
        present = schema_properties(spec, schema)
        if not present:
            problems.append(f"schema {schema} is gone")
            continue
        problems += [f"{schema}.{n} is gone" for n in names if n not in present]
    return problems


def save_snapshot(spec, state_dir):
    """Keeps the spec. Returns a note if it differs from the last one."""
    state_dir.mkdir(parents=True, exist_ok=True)
    snapshot = state_dir / "api-docs.json"
    new = json.dumps(spec, sort_keys=True, indent=1)
    note = None
    if snapshot.exists():
        old = snapshot.read_text(encoding="utf-8")
        if old != new:
            old_paths = set(json.loads(old).get("paths") or {})
            new_paths = set(spec.get("paths") or {})
            note = (f"The Grimmory API changed since the last run: "
                    f"{len(new_paths - old_paths)} paths added, {len(old_paths - new_paths)} removed.")
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            snapshot.rename(state_dir / f"api-docs.{stamp}.json")
    snapshot.write_text(new, encoding="utf-8")
    return note


def check_contract(client, state_dir):
    try:
        spec = client.api_spec()
    except Exception as error:
        return [f"cannot fetch the API spec from /api/openapi.json: {error}"], None
    return find_problems(spec), save_snapshot(spec, state_dir)
