"""Create a self-contained upload bundle without altering source data."""

import zipfile

from text2sql.data import ROOT


def main():
    out = ROOT / "artifacts/text-to-sql-colab.zip"
    out.parent.mkdir(exist_ok=True)
    files = []
    for name in (
        "text2sql",
        "tests",
        "notebooks",
        "scripts",
        "data/processed",
        "data/raw/spider/database",
    ):
        files.extend(
            p
            for p in (ROOT / name).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )
    files.extend(
        ROOT / n
        for n in (
            "pyproject.toml",
            "requirements.txt",
            "requirements-colab.txt",
            "README.md",
            "COLAB.md",
        )
    )
    files.extend(
        ROOT / "data/raw/spider" / n
        for n in ("train_spider.json", "dev.json", "tables.json")
    )
    with zipfile.ZipFile(
        out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3
    ) as z:
        for p in sorted(set(files)):
            z.write(p, p.relative_to(ROOT))
    print(f"{out}: {out.stat().st_size / 1024**2:.1f} MiB")


if __name__ == "__main__":
    main()
