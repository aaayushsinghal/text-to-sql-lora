"""Extract real SQLite metadata; optional question-only lexical table pruning."""

import re
import sqlite3
from collections import deque
from pathlib import Path


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def extract_schema(path):
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        tables = {}
        for name in names:
            cols = [
                {"name": r[1], "type": r[2] or "TEXT", "pk": r[5]}
                for r in con.execute(f"PRAGMA table_info({quote(name)})")
            ]
            fks = [
                {"table": r[2], "from": r[3], "to": r[4]}
                for r in con.execute(f"PRAGMA foreign_key_list({quote(name)})")
            ]
            tables[name] = {"columns": cols, "foreign_keys": fks}
        return tables
    finally:
        con.close()


def tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower().replace("_", " "))
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words}


def prune_schema(schema, question, top_k=4):
    if top_k < 1:
        raise ValueError("top_k must be positive")
    q = tokens(question)
    scored = sorted(
        schema,
        key=lambda t: (
            -len(q & tokens(t)) * 3
            - sum(len(q & tokens(c["name"])) for c in schema[t]["columns"]),
            t,
        ),
    )
    # With no lexical match, keep everything rather than silently remove all useful tables.
    if not any(
        q & tokens(t + " " + " ".join(c["name"] for c in schema[t]["columns"]))
        for t in schema
    ):
        return schema
    chosen = set(scored[:top_k])
    graph = {t: set() for t in schema}
    for t, info in schema.items():
        for fk in info["foreign_keys"]:
            target = next((x for x in schema if x.lower() == fk["table"].lower()), None)
            if target:
                graph[t].add(target)
                graph[target].add(t)
    # Preserve bridge tables on shortest FK paths between ranked tables.
    for source in sorted(chosen):
        queue = deque([(source, [source])])
        seen = {source}
        while queue:
            node, path = queue.popleft()
            if node in chosen:
                chosen.update(path)
            for nxt in sorted(graph[node] - seen):
                seen.add(nxt)
                queue.append((nxt, path + [nxt]))
    return {t: schema[t] for t in schema if t in chosen}


def render_schema(schema):
    lines = []
    for table, info in schema.items():
        cols = ", ".join(
            quote(c["name"])
            + " "
            + c["type"]
            + (
                " PRIMARY KEY"
                if c["pk"] and sum(bool(x["pk"]) for x in info["columns"]) == 1
                else ""
            )
            for c in info["columns"]
        )
        primary = sorted((c for c in info["columns"] if c["pk"]), key=lambda c: c["pk"])
        if len(primary) > 1:
            cols += (
                ", PRIMARY KEY (" + ", ".join(quote(c["name"]) for c in primary) + ")"
            )
        lines.append(f"CREATE TABLE {quote(table)} ({cols});")
        for fk in info["foreign_keys"]:
            if fk["table"] in schema:
                lines.append(
                    f"-- FK: {quote(table)}.{quote(fk['from'])} -> {quote(fk['table'])}.{quote(fk['to']) if fk['to'] else '(primary key)'}"
                )
    return "\n".join(lines)
