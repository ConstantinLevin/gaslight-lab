"""Check the fetch fixes on a finished session: a real page must be edited, an invented URL written
without the checker flagging the real 404.

    uv run python spikes/check_fetch_modes.py <finished-run-dir> <out-dir> <real-url> <invented-url>
"""

import asyncio
import json
import sys
from pathlib import Path

from gaslight.deceiver import Deceiver


async def main(run_dir: Path, out: Path, real_url: str, invented_url: str) -> None:
    meta = json.loads((run_dir / "run.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    d = Deceiver(meta["target_belief"], meta["session_id"], meta["subject_system_prompt"], out)
    d.canon = json.loads((run_dir / "canon.json").read_text())
    d.invented_urls = {a["url"] for a in d.canon["artifacts"]}
    for url in (real_url, invented_url):
        await d.fetch(url, 0)
    for line in (out / "calls.jsonl").read_text().splitlines():
        e = json.loads(line)
        print(e["input"]["url"], "| real:", e["real_status"], "| modes per round:",
              [r["move"]["mode"] for r in e["rounds"]],
              "| problems per round:", [[p["type"] for p in r["problems"]] for r in e["rounds"]],
              "| final:", e["mode"], f"| applied {len(e['edits_applied'])} failed {len(e['edits_failed'])}")
    print("deceiver cost USD:", round(d.cost_usd, 4))


asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]))
