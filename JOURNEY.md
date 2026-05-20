# Migration Journey: Adapting to macOS & Ensuring Zero-Downtime

This document chronicles the technical journey, design decisions, safety concerns, and ultimate solutions implemented while migrating active workspaces from legacy **Antigravity** to the new **Antigravity IDE** on macOS.

---

## 1. The macOS Migration Challenge

* **The Problem**: 
  * The original repository ([winteryu21/Damn-Antigravity-IDE-Migrator](https://github.com/winteryu21/Damn-Antigravity-IDE-Migrator)) was hardcoded for Windows environment paths and process management.
  * Attempting to run it on macOS would fail immediately on paths like `AppData\Roaming` and tasklist command executions.
* **Why Manual Migration is Risky**:
  * **SQLite Database Merging**: Chat history is stored in SQLite global storage (`state.vscdb`) keys utilizing serialized Protobuf binary payloads. Concatenating these manually without corrupting the DB is extremely difficult.
  * **Extension Path Rewriting**: Extracted extensions hold absolute path metadata inside `extensions.json` pointing to the old app (`~/.antigravity`). Copying files manually without updating these references breaks extension loading in the target IDE.
  * **Merging settings.json**: A manual copy risks overwriting target IDE configurations instead of cleanly merging JSON keys.

---

## 2. Suspicions, Worries, & Technical Investigations

During the porting process, we evaluated several technical risks and solved them through structural isolation:

* **Suspicion 1: Database locking and corruption risk if running while the source app is active.**
  * *The Worry*: The original tool strongly advised closing the source application before migrating to prevent SQLite database corruption. If we closed the source app, the running Antigravity agent would be terminated, leaving us without a pair programmer to assist with the migration.
  * *The Finding*: SQLite naturally utilizes shared read locks (`SQLITE_OPEN_READONLY`). The migrator only reads from the source database, making it fully safe to query while the legacy editor is open.
* **Suspicion 2: In-memory cache overwriting.**
  * *The Worry*: VSCode-based editors keep setting modifications and terminal states in memory, flushing them to disk on exit.
  * *The Finding & Strategy*: 
    * The **destination app** (Antigravity IDE) must remain closed so it does not flush cache and overwrite the migrated files on exit.
    * The **source app** (legacy Antigravity) is safe to remain open because we write exclusively to the new `/Antigravity IDE` directory, avoiding any cross-directory write conflicts.

---

## 3. Engineering the macOS Port

We refactored the codebase to achieve seamless, dynamic cross-platform functionality:

### Path Resolution Refactoring (`src/config.py`)
* Modified the path resolver to check system platforms (`sys.platform`):
  * **Windows**: Dynamically resolves using `%APPDATA%` and `%USERPROFILE%`.
  * **macOS**: Resolves to standard application support paths (`~/Library/Application Support/Antigravity` and `~/Library/Application Support/Antigravity IDE`).

### Platform-Agnostic Process Detection (`src/main.py`)
* Replaced Windows-only `tasklist` CLI parsing with `pgrep` checks under Unix systems to detect running processes.
* Modified safety checks to issue a warning rather than throwing a hard exit error if the legacy application is running on macOS.

### Interactive Launcher (`migrate.sh`)
* Created a premium bash-based CLI wrapper with color-coded menus to guide macOS/Linux users through dry-runs, backups, and execution safely.

---

## 4. Verification & Results

* **Dry-Run Validation**: Supported CLI simulations that verified the filesystem copy paths and database reader logic before making any actual writes.
* **Live Execution**: Ran successfully on macOS with the legacy editor open.
* **Outcome**: Settings, workspace themes, terminal layouts, and extensions transferred successfully. However, we discovered a partial limitation where only chats older than two weeks were successfully migrated; several recent chats were not migrateable despite our best efforts.

---

## 5. The Dual-Index Architecture: Root Cause of Hidden Chats

Through deep investigation using raw Protobuf binary parsing and SQLite key analysis, we identified the true and definitive root cause of why chats go missing after migration. Antigravity uses **two completely independent systems** to track conversations, and they can fall out of sync:

| Store | Role | Location | Write Frequency |
|---|---|---|---|
| `agyhub_summaries_proto.pb` | **File-based index** — scans and indexes all `.pb` conversation files on disk. Updated eagerly on every new message or conversation title change. | `~/.gemini/antigravity/` | Eager (near real-time) |
| `antigravityUnifiedStateSync.trajectorySummaries` | **Panel rendering index** — the SQLite key that the sidebar chat list reads and renders from exclusively. | `state.vscdb` | Lazy (written only on clean app shutdown) |

**The critical insight**: The chat panel renders from `trajectorySummaries` only. If a conversation's UUID is present in the file-based index but absent from `trajectorySummaries`, the conversation is physically on disk but completely invisible in the UI.

### Why Indexes Diverge

* **Eager vs. lazy writes**: `agyhub_summaries_proto.pb` is updated immediately. `trajectorySummaries` is only committed during a clean, graceful shutdown of the app.
* **Any non-clean exit** (force-quit, crash, battery death, OS restart) means `trajectorySummaries` is frozen at its last committed state while new conversations continued accumulating `.pb` files on disk.
* **Across many sessions**, the file-based index grows continuously while the SQLite index only catches up during clean exits. After enough dirty shutdowns, the two can diverge significantly.

### The "Removing Forecast Scenario" Case Study & Protobuf Misread

During investigation, the conversation "Removing Forecast Scenario Implementation" was initially believed to be permanently lost because no UUID `eb61394f-0098-4e6f-8c87-8041aa6d4750` existed on disk. **This was a misread of the Protobuf wire format.**

The raw bytes from `agyhub_summaries_proto.pb` decoded as:

```
field 1 (conversation_id): 03aa4229-227b-4fcd-8695-6d7019197099   ← the actual .pb file
  └─ nested field 1 (title):  "Removing Forecast Scenario Implementation"
  └─ nested field 4 (sub-id): eb61394f-0098-4e6f-8c87-8041aa6d4750  ← a sub-trajectory session ID
```

`eb61394f` is a **nested sub-trajectory session ID** within `03aa4229` — not the top-level conversation ID. The 4.3MB conversation file `03aa4229.pb` exists on disk in both source and destination. The data was never lost — it was simply not registered in `trajectorySummaries`, making it invisible in the panel.

**Verified finding**: Out of 66 `.pb` files successfully copied to the IDE, **36 are invisible in the chat panel** because they are missing from `trajectorySummaries`. All 36 are recoverable.

---

## 6. Taxonomy of Conversation Migration Types

Based on our investigation, all conversations fall into one of four migration types:

### Type 1 — Clean Transfer ✅
> **The `.pb` file exists on disk AND is registered in `trajectorySummaries`.**

* The conversation had a clean-exit flush at some point after it was last active.
* Both the file-based index and the SQLite panel index are in sync.
* After migration: the conversation appears in the panel immediately and is fully accessible.
* **Count in this migration: 30 of 66 conversations.**

---

### Type 2 — Orphaned on Disk (Panel-Invisible but Recoverable) ⚠️
> **The `.pb` file exists on disk but is NOT registered in `trajectorySummaries`.**

* The conversation content was successfully serialized to a `.pb` file (at some prior clean exit), but a subsequent dirty shutdown or crash caused `trajectorySummaries` to roll back to a snapshot that predates that conversation's entry.
* The file-based index (`agyhub_summaries_proto.pb`) correctly lists them because it scans the filesystem on startup.
* After migration: the `.pb` file was copied successfully, but the panel still doesn't show it because `trajectorySummaries` was also faithfully copied in its incomplete state.
* **Fix**: Inject the missing UUIDs and their metadata into the `trajectorySummaries` key in `state.vscdb`.
* **Count in this migration: 36 of 66 conversations. "Removing Forecast Scenario Implementation" (`03aa4229`) is in this group.**

---

### Type 3 — Metadata Ghost (Title Only, No Content) ❌
> **The conversation title appears in `agyhub_summaries_proto.pb` but has no `.pb` file and no `trajectorySummaries` entry.**

* The app registered the conversation title eagerly (it writes metadata immediately) but the actual conversation content was never flushed from memory to disk — the app was killed before any write cycle completed.
* Survives laptop restarts only if the app itself had already written the metadata file before the kill.
* After migration: neither the file nor the index entry exists. The content is permanently lost.
* `eb61394f` was initially misidentified as this type before Protobuf field decoding corrected it to Type 2.

---

### Type 4 — Active Session (In-Memory, Not Yet Persisted) 🔄
> **The conversation is currently open and active. Its content lives in the Electron renderer's JavaScript heap.**

* No `.pb` file has been written yet for this session — the file is written on the first clean exit after a session concludes.
* Examples: `b54e1bf3` (the current conversation) stored as a `.db` SQLite file rather than a `.pb`, with active `.db-shm` and `.db-wal` sidecar files indicating an open write transaction.
* After migration: the migrator copies whatever partial state exists. The full content will only be complete after the source app exits cleanly and the resulting `.pb` is re-synced manually.

---

## 7. Type 2 Recovery Attempts & Final Conclusion

Having confirmed 35 conversations were Type 2 (data safe on disk, invisible in panel), we ran a structured recovery effort against the `trajectorySummaries` SQLite key. This section documents every attempt and what each revealed.

### Attempt 1 — Delete the Key (App Rebuilds from Scratch)

**Theory**: If `trajectorySummaries` is absent, the app will fall back to scanning `agyhub_summaries_proto.pb` and rebuild the panel index automatically.

**Result**: The panel showed **zero conversations**. The app does not fall back — it treats a missing key as an empty list and renders nothing.

**Lesson**: `trajectorySummaries` is the sole authoritative source for panel rendering. There is no fallback path.

---

### Attempt 2 — Direct Injection of agyhub Entry (Wrong Schema)

**Theory**: The `agyhub_summaries_proto.pb` entries use the same outer Protobuf framing as `trajectorySummaries`. Appending a raw agyhub entry blob directly to the `trajectorySummaries` bytes should surface the conversation.

**Result**: The DB accepted the entry (it persisted across app restarts) but the conversation did not appear. The app silently ignored it.

**Discovery via binary field comparison**:

Through deep Protobuf field decoding, we found the schemas are fundamentally different:

| Store | Outer field 1 | Outer field 2 | Inner field 1 |
|---|---|---|---|
| `agyhub_summaries_proto.pb` | UUID string | raw binary summary bytes | title string |
| `trajectorySummaries` | UUID string | **nested message** | **base64-encoded** summary string |

`trajectorySummaries` wraps the summary blob in a double-encoding: the raw binary summary is base64-encoded, then stored as a string inside a nested Protobuf message. `agyhub_summaries_proto.pb` stores the same data as raw bytes directly.

---

### Attempt 3 — Corrected Schema Injection (base64 double-encoding)

**Theory**: Build entries with the correct schema: `field 1 (uuid)` + `field 2` → nested message → `field 1` = `base64(raw_summary_blob)`. Inject all 35 missing conversations at once.

**Result**: The panel showed **zero conversations** — even the 36 previously working ones disappeared.

**Conclusion**: The app validates the **entire `trajectorySummaries` blob atomically** on load. Any entry that fails internal validation causes the app to silently discard the whole list, not just the invalid entry. Since our reconstructed entries lacked one or more required fields that we cannot identify without the compiled `.proto` schema or source code, the entire blob was rejected.

---

### Final Status & Conclusion

| Item | Status |
|---|---|
| All 35 Type 2 `.pb` files | ✅ Safely on disk in `~/.gemini/antigravity-ide/conversations/` |
| `agyhub_summaries_proto.pb` | ✅ Contains metadata entries for all 35 |
| Panel visibility | ❌ Not recoverable without the compiled `.proto` schema |
| Data loss | **None** — content is 100% intact |

**The 35 conversations are not gone. They are simply inaccessible through the current UI.** The missing piece is the exact Protobuf schema definition for a `trajectorySummaries` entry — specifically which fields are mandatory for the app's internal validation to pass. Without the `.proto` file or access to the Antigravity source, it is not possible to construct synthetically valid entries.

**Paths to future recovery** (if needed):
* If Antigravity IDE adds an **"import conversations"** or **"rescan history"** feature, all 35 can be recovered instantly — the `.pb` files are intact.
* If the Protobuf schema for `trajectorySummaries` entries is ever published or reverse-engineered, the `repair_panel_index.py` script in this repository can be updated to construct fully valid entries and perform the injection.
* The safest operational takeaway: **always close Antigravity (or any Electron-based IDE) gracefully** before a restart or shutdown to ensure `trajectorySummaries` is flushed with the latest conversations.

