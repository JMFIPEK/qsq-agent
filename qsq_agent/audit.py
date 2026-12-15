"""Audit trail: every tool call of the wrapper is appended to <run_dir>/audit.jsonl.

Data preparation is not deterministic (it contains judgment calls), so the wrapper does not
claim reproducibility for it. It claims traceability instead: each call is logged with its
inputs, parameters and a short result summary, so a reviewer can audit a run afterwards.
"""

from __future__ import annotations

import functools
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_dir(path: str | Path, pattern: str = "**/*.csv") -> str:
    """One hash over all files matching pattern (sorted relative paths + file hashes)."""
    root = Path(path)
    h = hashlib.sha256()
    for p in sorted(root.glob(pattern)):
        h.update(p.relative_to(root).as_posix().encode())
        h.update(sha256_file(p).encode())
    return h.hexdigest()


def _jsonable(x: Any) -> Any:
    if isinstance(x, Path):
        return x.as_posix()
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if hasattr(x, "item"):  # numpy scalar
        return x.item()
    return x


def log_event(run_dir: str | Path, actor: str, event: str, **payload: Any) -> None:
    """Append one event. actor is 'tool', 'agent' or 'human'."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "actor": actor, "event": event, **_jsonable(payload)}
    with open(run_dir / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def audited(summary: Callable[[Any], Any] | None = None):
    """Decorator for toolbox functions that take run_dir as first argument."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(run_dir, *args, **kwargs):
            t0 = time.perf_counter()
            out = fn(run_dir, *args, **kwargs)
            log_event(run_dir, "tool", fn.__name__, args=list(args), kwargs=kwargs,
                      result=summary(out) if summary else None,
                      duration_s=round(time.perf_counter() - t0, 3))
            return out
        return wrapper
    return deco
