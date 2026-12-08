#!/usr/bin/env python3
"""
backup_tool.py - Versioned folder backups with automatic restore test.

Portfolio sample by Hugo Hernandez. Standard library only (Python 3.8+), Windows, macOS or Linux.

  backup   Creates a dated ZIP of a folder in the destination (external drive, NAS or a
           cloud-synced folder), with a SHA-256 manifest of every file inside.
  prune    Keeps the last N daily backups (+ the first backup of each of the last M months).
  verify   Restore test: extracts random files from the latest backup to a temp folder and
           checks them against the manifest. Proves the backup can actually be restored.
  restore  Restores one file or the whole backup to a folder you choose (never overwrites
           the original location unless you point it there).

Every action is appended to backup_log.csv in the destination, so the client can see
at a glance when the last good backup and the last restore test happened.

Examples:
  python backup_tool.py backup  --source "C:/Users/Ana/Documents" --dest "E:/Backups/Documents"
  python backup_tool.py prune   --dest "E:/Backups/Documents" --keep-daily 14 --keep-monthly 6
  python backup_tool.py verify  --dest "E:/Backups/Documents" --samples 5
  python backup_tool.py restore --dest "E:/Backups/Documents" --to "C:/Restored" [--file "Invoices/2026-11.pdf"]

Schedule it (Windows): Task Scheduler > Create Basic Task > Daily > Start a program:
  program: python   arguments: "C:/tools/backup_tool.py" backup --source ... --dest ...
"""
import argparse
import zlib
import csv
import hashlib
import json
import os
import random
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

LOG_NAME = "backup_log.csv"
PREFIX = "backup_"
MANIFEST = "_manifest.json"


def sha256(path_or_bytes):
    h = hashlib.sha256()
    if isinstance(path_or_bytes, bytes):
        h.update(path_or_bytes)
    else:
        with open(path_or_bytes, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def log(dest, action, result, detail):
    path = Path(dest) / LOG_NAME
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["timestamp", "action", "result", "detail"])
        w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), action, result, detail])
    print(f"[{action}] {result}: {detail}")


def list_backups(dest):
    return sorted(Path(dest).glob(PREFIX + "*.zip"))


def cmd_backup(a):
    src, dest = Path(a.source).resolve(), Path(a.dest).resolve()
    if not src.is_dir():
        sys.exit(f"Source folder not found: {src}")
    if dest == src or src in dest.parents:
        sys.exit("Destination must not be inside the source folder.")
    dest.mkdir(parents=True, exist_ok=True)
    name = dest / f"{PREFIX}{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.zip"
    tmp = name.with_suffix(".partial")
    manifest, skipped, total = {}, [], 0
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for root, _dirs, files in os.walk(src):
            for fn in files:
                p = Path(root) / fn
                rel = p.relative_to(src).as_posix()
                try:
                    manifest[rel] = sha256(p)
                    z.write(p, rel)
                    total += p.stat().st_size
                except (PermissionError, OSError) as e:  # e.g. file open in another program
                    skipped.append(f"{rel} ({e.__class__.__name__})")
        z.writestr(MANIFEST, json.dumps({"source": str(src), "created": datetime.now().isoformat(),
                                         "files": manifest, "skipped": skipped}, indent=1))
    tmp.rename(name)  # only complete backups get the .zip name
    result = "OK" if not skipped else "WARNING"
    log(dest, "backup", result, f"{name.name}: {len(manifest)} files, {total/1e6:.1f} MB, {len(skipped)} skipped")
    for s in skipped[:10]:
        print("  skipped:", s)


def cmd_prune(a):
    backups = list_backups(a.dest)
    keep = set(backups[-a.keep_daily:]) if a.keep_daily > 0 else set()
    by_month = {}
    for b in backups:
        by_month.setdefault(b.name[len(PREFIX):len(PREFIX) + 7], b)  # first backup of each month
    keep.update(sorted(by_month.values())[-a.keep_monthly:] if a.keep_monthly > 0 else [])
    removed = [b for b in backups if b not in keep]
    for b in removed:
        b.unlink()
    log(a.dest, "prune", "OK", f"kept {len(keep)}, removed {len(removed)}")


def cmd_verify(a):
    backups = list_backups(a.dest)
    if not backups:
        log(a.dest, "verify", "FAIL", "no backups found")
        sys.exit(1)
    latest = backups[-1]
    try:
        with zipfile.ZipFile(latest) as z:
            bad = z.testzip()
            if bad:
                log(a.dest, "verify", "FAIL", f"{latest.name}: corrupt member {bad}")
                sys.exit(1)
            files = json.loads(z.read(MANIFEST))["files"]
            sample = random.sample(sorted(files), min(a.samples, len(files)))
            errors = []
            with tempfile.TemporaryDirectory() as tmpdir:
                for rel in sample:
                    out = z.extract(rel, tmpdir)
                    if sha256(out) != files[rel]:
                        errors.append(rel)
    except (zipfile.BadZipFile, zlib.error, KeyError, ValueError, OSError) as e:
        log(a.dest, "verify", "FAIL", f"{latest.name}: backup is damaged and cannot be read")
        sys.exit(1)
    if errors:
        log(a.dest, "verify", "FAIL", f"{latest.name}: {len(errors)} of {len(sample)} files differ")
        sys.exit(1)
    log(a.dest, "verify", "OK", f"{latest.name}: restored {len(sample)} random files, all checksums match")


def cmd_restore(a):
    backups = list_backups(a.dest)
    if not backups:
        sys.exit("No backups found.")
    chosen = backups[-1] if not a.backup else Path(a.dest) / a.backup
    target = Path(a.to)
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(chosen) as z:
        names = [n for n in z.namelist() if n != MANIFEST]
        if a.file:
            names = [n for n in names if n == a.file]
            if not names:
                sys.exit(f"{a.file} not found in {chosen.name}")
        for n in names:
            if Path(n).is_absolute() or ".." in Path(n).parts:
                continue  # never write outside the target folder
            z.extract(n, target)
    log(a.dest, "restore", "OK", f"{len(names)} files from {chosen.name} to {target}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup"); b.add_argument("--source", required=True); b.add_argument("--dest", required=True)
    p = sub.add_parser("prune"); p.add_argument("--dest", required=True)
    p.add_argument("--keep-daily", type=int, default=14); p.add_argument("--keep-monthly", type=int, default=6)
    v = sub.add_parser("verify"); v.add_argument("--dest", required=True); v.add_argument("--samples", type=int, default=5)
    r = sub.add_parser("restore"); r.add_argument("--dest", required=True); r.add_argument("--to", required=True)
    r.add_argument("--file"); r.add_argument("--backup", help="backup file name (default: latest)")
    a = ap.parse_args()
    {"backup": cmd_backup, "prune": cmd_prune, "verify": cmd_verify, "restore": cmd_restore}[a.cmd](a)


if __name__ == "__main__":
    main()
