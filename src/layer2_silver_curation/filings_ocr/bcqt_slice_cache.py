"""Slice cache loader for BCQT governance PDF appendix extraction."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Set


def load_slice_cache(slice_path: Path, exclude_file_ids: Set[str]) -> Dict[tuple[str, str], Dict[str, Any]]:
    """Load cached per-slice extraction results from JSONL, skipping excluded file IDs."""
    cache: Dict[tuple[str, str], Dict[str, Any]] = {}
    if not slice_path.exists():
        return cache
    with open(slice_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                fid = str(rec.get("file_id") or "")
                lbl = str(rec.get("label") or "")
                res = rec.get("res")
                if fid and lbl and isinstance(res, dict) and fid not in exclude_file_ids:
                    cache[(fid, lbl)] = res
            except Exception:
                continue
    return cache


_load_slice_cache = load_slice_cache
