"""Per-source health checks for the data build.

A source can answer HTTP 200 and still be broken (an error body, or zero
records where it used to give many). These helpers turn both cases into an
explicit, named failure and print a per-source summary at the end of a run.
"""

import json
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

COUNTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "source_counts.json")


class SourceFailure(Exception):
    """A source reported failure (or contributed nothing where it used to)."""

    def __init__(self, source: str, reason: str):
        super().__init__(f"{source}: {reason}")
        self.source = source
        self.reason = reason


def check_response_body(source: str, body: Any) -> None:
    """Raise SourceFailure if a decoded JSON body says the call failed."""
    if not isinstance(body, dict):
        return
    errors = body.get("errors")
    if body.get("success") is False or errors:
        detail = ""
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            detail = f" ({errors[0].get('errorType', '')} {errors[0].get('messageKey', '')})".rstrip()
        raise SourceFailure(source, "response body reports failure" + detail)


def load_counts(path: str = COUNTS_PATH) -> Dict[str, int]:
    try:
        with open(path, encoding="utf-8") as f:
            return {k: int(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_counts(counts: Dict[str, int], path: str = COUNTS_PATH) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(counts, f, indent=2, sort_keys=True)


def evaluate(
    counts: Dict[str, int],
    previous: Dict[str, int],
    failures: Optional[Dict[str, str]] = None,
) -> Tuple[List[str], Dict[str, str]]:
    """Return (report lines, failed sources {name: reason}).

    A source fails if it raised, or returned 0 where its previous count was > 0.
    """
    failed: Dict[str, str] = dict(failures or {})
    for name, now in counts.items():
        before = previous.get(name, 0)
        if name not in failed and now == 0 and before > 0:
            failed[name] = f"returned 0 records, previously {before}"
    lines = []
    for name in sorted(counts):
        now, before = counts[name], previous.get(name)
        prev_txt = "n/a" if before is None else str(before)
        if name in failed:
            lines.append(f"  !!! SOURCE FAILED: {name}: now {now}, before {prev_txt} - {failed[name]}")
        else:
            lines.append(f"  ok  {name}: now {now}, before {prev_txt}")
    return lines, failed


def run_source(name: str, fetch: Callable[[], Any], failures: Dict[str, str]) -> Any:
    """Run a fetcher; on SourceFailure record it, print loudly, return None."""
    try:
        return fetch()
    except SourceFailure as e:
        failures[name] = e.reason
        print(f"  !!! SOURCE FAILED: {name}: {e.reason}")
        return None
