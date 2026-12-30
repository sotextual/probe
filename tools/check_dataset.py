"""Validate structural relationships in the recorded evidence."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

rows = json.loads((ROOT / "bench/data/plain_messages.json").read_text())
splits = {"tune": set(), "check": set()}
for row in rows:
    text = row["message"].strip().casefold()
    split = row["split"]
    if not text or split not in splits or text in splits[split]:
        raise SystemExit("empty message, invalid split, or duplicate within split")
    splits[split].add(text)
if not all(splits.values()) or splits["tune"] & splits["check"]:
    raise SystemExit("empty split or exact normalized message leakage")
print(f"Tune: {len(splits['tune'])}; check: {len(splits['check'])}; exact overlap: 0")
