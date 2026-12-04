"""Calls to the Atlas city API on the local Docker network."""
import json
import os
from urllib.request import Request, urlopen


def api_root():
    return os.environ.get("ATLAS_API_ROOT", "").rstrip("/")


def atlas_json(path, body=None, *, timeout=10):
    root = api_root()
    if not root:
        raise OSError("The Atlas city service is unavailable.")
    headers = {"Content-Type": "application/json"} if body is not None else {}
    data = json.dumps(body).encode() if body is not None else None
    with urlopen(Request(root + path, data=data, headers=headers), timeout=timeout) as response:
        return json.load(response)
