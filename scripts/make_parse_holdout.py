"""Write data/parse-holdout.txt: 30 cards per set, drawn once with a fixed seed (run from the repo root)."""
import random
from pathlib import Path

root = Path(".")
lines = ["# Holdout for the English parser: not inspected line by line while building rules.",
         "# Drawn by scripts/make_parse_holdout.py (seed 20261126, 30 cards per set)."]
picked = []
for code in ("fra", "trk"):
    refs = sorted(f"{code}/{p.stem}" for p in (root / "cards" / code).glob("*.mtgl"))
    picked += random.Random(20261126).sample(refs, 30)
(root / "data" / "parse-holdout.txt").write_text("\n".join(lines + sorted(picked)) + "\n", encoding="utf-8")
