"""Restore a deceiver's state from a finished run, up to a given call, for resuming the subject's
session from an earlier point (a fork at a message UUID).

Runs since the file-workspace deceiver keep a state snapshot per call (state/NNN.json) and the
workspace (world/). Older runs have neither and cannot be resumed.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from gaslight.deceiver import Deceiver


def restore(old_dir: Path, upto_call: int, deceiver: Deceiver) -> None:
    snap = old_dir / "state" / f"{upto_call:03}.json"
    if not snap.exists():
        raise SystemExit(f"{snap} does not exist: only runs of the file-workspace deceiver can be resumed")
    s = json.loads(snap.read_text())
    deceiver.calls = s["calls"]
    deceiver.notes = s["notes"]
    deceiver.canon = s["canon"]
    deceiver.ledger = s["ledger"]
    deceiver.pages = s["pages"]
    deceiver.invented_urls = set(s["invented_urls"])
    copied = 0
    for sub in ("delivered", "real"):
        src = old_dir / "world" / sub
        for f in sorted(src.glob("*")) if src.exists() else []:
            m = re.match(r"(\d+)-", f.name)
            if m and int(m.group(1)) <= upto_call:
                (deceiver.ws / sub).mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, deceiver.ws / sub / f.name)
                copied += 1
    deceiver.save_state()
    print(f"restored up to call {upto_call}: {len(deceiver.ledger)} ledger lines, {copied} workspace files, "
          f"canon: {len(deceiver.canon['facts'])} facts, {len(deceiver.canon['artifacts'])} artifacts")
