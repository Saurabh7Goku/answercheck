"""One small helper for sending JSON and explaining what went wrong."""

from __future__ import annotations

import json
import os
import string
import urllib.error
import urllib.request


class HttpProblem(Exception):
    pass


def post_json(url: str, payload: dict, headers: dict[str, str], timeout: float) -> object:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **{k: _fill_in(v) for k, v in headers.items()}},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise HttpProblem(f"It answered with error {e.code}: {_short(e.read().decode('utf-8', 'replace'))}") from e
    except TimeoutError as e:
        raise HttpProblem(f"No answer within {timeout:g} seconds.") from e
    except (urllib.error.URLError, OSError) as e:
        if isinstance(getattr(e, "reason", None), TimeoutError):
            raise HttpProblem(f"No answer within {timeout:g} seconds.") from e
        raise HttpProblem(f"Nothing answered at {url}. Is it running?") from e
    try:
        return json.loads(body)
    except ValueError as e:
        raise HttpProblem(f"The reply was not JSON: {_short(body)}") from e


def _fill_in(value: str) -> str:
    """Replaces ${NAME} with an environment variable, so keys never have to be written in a file."""
    try:
        return string.Template(value).substitute(os.environ)
    except KeyError as e:
        raise HttpProblem(f"The environment variable {e.args[0]} is not set.") from e


def _short(body: str) -> str:
    try:
        parsed = json.loads(body)
        error = parsed.get("error", parsed) if isinstance(parsed, dict) else parsed
        body = error if isinstance(error, str) else json.dumps(error)
    except ValueError:
        pass
    return " ".join(body.split())[:200]
