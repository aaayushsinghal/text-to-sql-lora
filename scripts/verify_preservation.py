import json

from text2sql.data import ROOT, digest

files = json.loads((ROOT / "reports/original_files.sha256.json").read_text())
changed = [
    p for p, h in files.items() if not (ROOT / p).is_file() or digest(ROOT / p) != h
]
if changed:
    raise SystemExit(f"Original files changed: {changed}")
print(f"All {len(files)} original files are unchanged.")
