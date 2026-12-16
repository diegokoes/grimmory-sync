import json
import urllib.request

USER_AGENT = "grimmory-sync/0.1 (personal library script)"


def request_json(method, url, body=None, token=None, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", USER_AGENT)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        content_type = response.headers.get("Content-Type", "")
    if not raw.strip():
        return None
    # Grimmory answers unknown paths with its web page instead of a 404.
    if "html" in content_type:
        raise ValueError(f"{method} {url} returned an HTML page, not JSON")
    return json.loads(raw)
