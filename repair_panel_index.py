#!/usr/bin/env python3
"""
repair_panel_index.py
=====================
Restores all orphaned (Type 2) conversations to the Antigravity IDE chat panel.

ROOT CAUSE:
  The IDE chat panel renders exclusively from the SQLite key
  'antigravityUnifiedStateSync.trajectorySummaries' in state.vscdb.
  This key is a stale cache that only contains 36 of the 66 available
  conversations. The remaining 30 conversations have their .pb files on
  disk and are indexed in agyhub_summaries_proto.pb, but are invisible
  in the panel because they are absent from trajectorySummaries.

FIX:
  1. Back up the IDE state.vscdb before touching anything.
  2. Sync the latest agyhub_summaries_proto.pb from source → IDE so
     the app has the most up-to-date file-based index.
  3. DELETE the stale trajectorySummaries key from the IDE database.
     On next launch, Antigravity IDE will detect the missing key and
     rebuild it fresh from agyhub_summaries_proto.pb, making all 66
     conversations visible in the panel.

SAFETY:
  - A timestamped backup of state.vscdb is created before any write.
  - Only ONE key is deleted. No other data is modified.
  - The script is idempotent — safe to run multiple times.
"""

import os
import sys
import shutil
import sqlite3
import re
from datetime import datetime

# ── Paths ────────────────────────────────────────────────────────────────────

HOME = os.path.expanduser("~")

SRC_AGYHUB   = os.path.join(HOME, ".gemini/antigravity/agyhub_summaries_proto.pb")
IDE_AGYHUB   = os.path.join(HOME, ".gemini/antigravity-ide/agyhub_summaries_proto.pb")

IDE_DB       = os.path.join(
    HOME, "Library/Application Support/Antigravity IDE/User/globalStorage/state.vscdb"
)

BACKUP_DIR   = os.path.join(
    HOME, "Library/Application Support/Antigravity IDE/migration_backups"
)

PANEL_KEY    = "antigravityUnifiedStateSync.trajectorySummaries"
UUID_RE      = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)

# ── Helpers ───────────────────────────────────────────────────────────────────

def log(msg: str):
    print(f"[repair_panel_index] {msg}")


def count_uuids(data: bytes) -> int:
    return len(UUID_RE.findall(data.decode("latin-1", errors="replace")))


def get_pb_count(conv_dir: str) -> int:
    return len([f for f in os.listdir(conv_dir) if f.endswith(".pb")])

# ── Pre-flight checks ─────────────────────────────────────────────────────────

def preflight():
    errors = []
    for path, label in [
        (SRC_AGYHUB, "Source agyhub_summaries_proto.pb"),
        (IDE_AGYHUB, "IDE agyhub_summaries_proto.pb"),
        (IDE_DB,     "IDE state.vscdb"),
    ]:
        if not os.path.exists(path):
            errors.append(f"  MISSING: {label}\n    → {path}")
    if errors:
        log("Pre-flight FAILED. Required files not found:")
        for e in errors:
            print(e)
        sys.exit(1)
    log("Pre-flight checks passed.")


# ── Step 1: Backup ────────────────────────────────────────────────────────────

def backup_db() -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUP_DIR, f"repair_{ts}", "state.vscdb")
    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
    shutil.copy2(IDE_DB, backup_path)
    log(f"Backup created: {backup_path}")
    return backup_path


# ── Step 2: Sync agyhub_summaries_proto.pb ───────────────────────────────────

def sync_agyhub():
    src_data = open(SRC_AGYHUB, "rb").read()
    ide_data = open(IDE_AGYHUB, "rb").read()

    src_count = count_uuids(src_data)
    ide_count = count_uuids(ide_data)

    log(f"Source agyhub conversation references: {src_count}")
    log(f"IDE    agyhub conversation references: {ide_count}")

    if src_data == ide_data:
        log("agyhub_summaries_proto.pb is already identical — no sync needed.")
        return

    if src_count >= ide_count:
        shutil.copy2(SRC_AGYHUB, IDE_AGYHUB)
        log(f"Synced agyhub_summaries_proto.pb → IDE ({src_count} refs).")
    else:
        log(
            f"WARNING: IDE agyhub has MORE refs ({ide_count}) than source ({src_count}). "
            "Skipping sync to avoid overwriting newer IDE data."
        )


# ── Step 3: Delete stale trajectorySummaries ─────────────────────────────────

def clear_panel_cache():
    conn = sqlite3.connect(IDE_DB)
    cur  = conn.cursor()

    # Check current state
    cur.execute("SELECT value FROM ItemTable WHERE key = ?", (PANEL_KEY,))
    row = cur.fetchone()
    if row is None:
        log("trajectorySummaries key not found — nothing to delete (already clean).")
        conn.close()
        return

    import base64
    try:
        decoded  = base64.b64decode(row[0])
        existing = count_uuids(decoded)
    except Exception:
        existing = "?"

    log(f"Current trajectorySummaries contains ~{existing} conversation entries.")
    log("Deleting stale trajectorySummaries key...")

    cur.execute("DELETE FROM ItemTable WHERE key = ?", (PANEL_KEY,))
    conn.commit()
    conn.close()

    log("trajectorySummaries deleted successfully.")
    log("On next Antigravity IDE launch, the app will rebuild this index")
    log("from agyhub_summaries_proto.pb, making ALL conversations visible.")


# ── Step 4: Report ────────────────────────────────────────────────────────────

def report():
    ide_conv_dir = os.path.join(HOME, ".gemini/antigravity-ide/conversations")
    ide_agyhub   = open(IDE_AGYHUB, "rb").read()

    pb_count     = get_pb_count(ide_conv_dir)
    agyhub_count = count_uuids(ide_agyhub)

    print()
    print("=" * 55)
    print("  REPAIR COMPLETE")
    print("=" * 55)
    print(f"  .pb conversation files on disk : {pb_count}")
    print(f"  Entries in agyhub index        : {agyhub_count}")
    print(f"  trajectorySummaries cache      : CLEARED (will rebuild)")
    print()
    print("  NEXT STEPS:")
    print("  1. Ensure Antigravity IDE is fully closed.")
    print("  2. Launch Antigravity IDE.")
    print("  3. The app will rebuild the panel index from the file-based")
    print("     agyhub index — all conversations will appear in the panel.")
    print("=" * 55)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print()
    print("=" * 55)
    print("  Antigravity IDE Panel Index Repair")
    print("=" * 55)
    print()

    preflight()
    print()

    backup_db()
    print()

    sync_agyhub()
    print()

    clear_panel_cache()
    print()

    report()


if __name__ == "__main__":
    main()
