from __future__ import annotations
import os
import re
import sys
import time
import argparse
from pathlib import Path
from typing import Iterable, List
from dotenv import load_dotenv
import clickhouse_connect


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def subfolder_rank(parts: List[str]) -> int:
    ranks = {"create": 0, "build": 1, "view": 2}
    for p in parts:
        k = p.lower()
        if k in ranks:
            return ranks[k]
    return 1


def discover_sql(root: Path, match: str | None, max_files: int | None) -> List[Path]:
    files: List[Path] = []
    for p in root.rglob("*.sql"):
        if "/." in p.as_posix():
            continue 
        if match and match not in p.as_posix():
            continue
        files.append(p)
    def sort_key(p: Path):
        rel = p.relative_to(root)
        parts = rel.parts
        top = parts[0] if parts else ""
        rank = subfolder_rank(list(parts))
        return (natural_key(top), rank, natural_key(rel.as_posix()))

    files.sort(key=sort_key)
    if max_files:
        files = files[: max_files]
    return files

_env_pattern = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

def substitute_env(sql_text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        var = m.group(1)
        val = os.getenv(var)
        if val is None:
            raise KeyError(f"Environment variable {var} not set for substitution")
        return val
    return _env_pattern.sub(repl, sql_text)


def split_sql(text: str) -> List[str]:
    stmts: List[str] = []
    cur = []
    i = 0
    n = len(text)
    in_s = False 
    in_dline = False
    in_mcomment = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if not in_s and not in_mcomment and ch == '-' and nxt == '-':
            in_dline = True
            cur.append(ch)
            i += 1
        elif in_dline and ch == '\n':
            in_dline = False
            cur.append(ch)
        elif not in_s and not in_dline and ch == '/' and nxt == '*':
            in_mcomment = True
            cur.append(ch)
            i += 1
        elif in_mcomment and ch == '*' and nxt == '/':
            in_mcomment = False
            cur.append(ch)
            i += 1
        elif not in_dline and not in_mcomment and ch == "'":
            bs = (i > 0 and text[i - 1] == '\\')
            if not bs:
                in_s = not in_s
            cur.append(ch)
        elif ch == ';' and not in_s and not in_dline and not in_mcomment:
            stmt = ''.join(cur).strip()
            if stmt:
                stmts.append(stmt)
            cur = []
        else:
            cur.append(ch)
        i += 1
    tail = ''.join(cur).strip()
    if tail:
        stmts.append(tail)
    return stmts


def run_files(files: List[Path], client, continue_on_error: bool, echo: bool) -> int:
    start = time.time()
    executed = 0
    for path in files:
        sql_text = path.read_text(encoding='utf-8')
        try:
            sql_text = substitute_env(sql_text)
        except KeyError as ke:
            print(f"[SKIP] {path} — {ke}")
            if not continue_on_error:
                return 2
            continue

        statements = split_sql(sql_text)
        for idx, stmt in enumerate(statements, 1):
            if echo:
                print(f"\n-- {path.name} [{idx}/{len(statements)}]\n{stmt}\n")
            try:
                client.command(stmt)
            except Exception as ex:
                print(f"ERROR in {path} stmt {idx}: {ex}")
                if not continue_on_error:
                    return 1
        executed += 1
    dur = time.time() - start
    print(f"\nDone. Executed {executed} file(s) in {dur:.1f}s")
    return 0


def main() -> int:
    load_dotenv()

    ap = argparse.ArgumentParser(description="Run initdb SQL files against ClickHouse")
    ap.add_argument("--root", default="./initdb", help="Root folder containing .sql files")
    ap.add_argument("--dry-run", action="store_true", help="Only print execution plan (no queries)")
    ap.add_argument("--match", default=None, help="Only include files whose path contains this substring")
    ap.add_argument("--max-files", type=int, default=None, help="Limit number of files")
    ap.add_argument("--continue-on-error", action="store_true", help="Do not stop on first error")
    ap.add_argument("--echo", action="store_true", help="Print statements before executing")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    if not root.exists():
        print(f"Root folder not found: {root}")
        return 2

    files = discover_sql(root, args.match, args.max_files)
    if not files:
        print("No .sql files found")
        return 0

    print("Execution plan (ordered):")
    for f in files:
        print(" -", f.relative_to(root))

    if args.dry_run:
        return 0

    host = os.getenv("CLICKHOUSE_HOST", "localhost")
    port = int(os.getenv("CLICKHOUSE_PORT", "8123"))
    user = os.getenv("CLICKHOUSE_USER", "app")
    password = os.getenv("CLICKHOUSE_PASSWORD", "app123")
    database = os.getenv("CLICKHOUSE_DATABASE", "clickhouse_poc_2")

    client = clickhouse_connect.get_client(host=host, port=port, username=user, password=password, database=database)

    return run_files(files, client, continue_on_error=args.continue_on_error, echo=args.echo)

if __name__ == "__main__":
    sys.exit(main())