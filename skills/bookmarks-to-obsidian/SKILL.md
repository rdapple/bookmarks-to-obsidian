---
name: bookmarks-to-obsidian
description: Import Chrome bookmarks into an Obsidian vault — extract, fetch each URL, and create structured notes organized by PARA folders. Use when the user asks to import, organize, or convert browser bookmarks/favorites into Obsidian notes.
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Write
  - Edit
  - Glob
  - Grep
  - WebFetch
---

# /bookmarks-to-obsidian — Chrome Bookmarks → Obsidian Notes

Converts Chrome browser bookmarks into Obsidian notes: fetches each URL, extracts
title/meta/content, and writes structured markdown notes with frontmatter organized
by PARA folders.

**Trigger phrases:** "整理收藏夹", "导入书签", "bookmarks to notes", "bookmark import".

---

## Workflow

### Step 1: Discover vault structure

Ask for the vault path. List top-level folders to understand PARA (or custom) structure.
Identify Inbox, Projects, Areas, Resources, Archives.

### Step 2: Extract Chrome bookmarks

Chrome bookmarks live at:
```
C:\Users\<user>\AppData\Local\Google\Chrome\User Data\Default\Bookmarks
```

Write a small Python helper to flatten the JSON tree into a list of `{name, url, folder_path}` objects. Save as `bookmarks_export.json` in the vault root.

**Show the folder breakdown to the user for approval** before fetching anything.
This is the decision point — the user can adjust mappings before hundreds of URLs get fetched.

### Step 3: Map to vault folders

Show the proposed mapping. Adapt to the vault's actual structure:

| Chrome folder | Vault folder |
|---|---|
| GIS | 03-Resources/GIS |
| Python / coding | 03-Resources/Python |
| Tourism / 旅游 | 03-Resources/旅游 |
| Government / 政务 | 02-Areas/政务 |
| Teaching / 家教 | 02-Areas/家教 |
| Planning / 规划 | 02-Areas/规划 |
| Computer / 电脑 | 03-Resources/电脑 |
| Learning / 学习 | 03-Resources/学习 |
| Design / 素材 | 03-Resources/素材 |
| Project folders | 01-Projects/<name> |
| Unsorted / main bar | 00-Inbox (auto-categorized) |
| Other | 00-Inbox |

The unsorted bookmarks bar gets **auto-categorized** by domain and keyword heuristics
(see `scripts/process_bookmarks.py` for the rules).

### Step 4: Generate index notes

Create a **MOC index note** per category with frontmatter, link list, and nav backlinks.
Create a **master index** at `03-Resources/Chrome书签总索引.md`.

### Step 5: Fetch URLs and create notes

The processing script is at `scripts/process_bookmarks.py` in this repo.
**Copy it to the vault root** before running:

```bash
cp <repo>/scripts/process_bookmarks.py <vault>/process_bookmarks.py
```

Key features (v2 improvements over v1):
- **UTF-8 enforced** — no encoding crashes on Chinese Windows
- **Domain-suffixed filenames** — prevents name collisions (~33 fixed)
- **All temp files in vault root** — no `/tmp` dependency
- **Checkpoint resume** — `progress.json` tracks completed URLs; restart safely
- **Smart content extraction** — prioritizes `<article>`, `<main>`, `[role="main"]`
- **Auto-tagging** — tags from domain + content keywords
- **Auto-categorization** — unsorted bookmarks classified by domain/title heuristics
- **Summary excerpt** — first 300 chars in frontmatter for quick preview

Install dependencies if needed:
```bash
python -m pip install requests beautifulsoup4 -q
```

### Step 6: Parallel execution

Process categories in parallel background batches. Small categories together,
large ones individually:

```bash
# Small batch
python process_bookmarks.py bookmarks_export.json <vault> \
  "书签栏/书签栏/Python" "书签栏/书签栏/各平台_万绿湖" \
  "书签栏/书签栏/学习" "书签栏/书签栏/家教材料" \
  "书签栏/书签栏/政务" "书签栏/书签栏/规划" \
  "书签栏/书签栏/资源、素材" "其他书签/其他书签" &

# Medium batches
python process_bookmarks.py bookmarks_export.json <vault> "书签栏/书签栏/旅游" &
python process_bookmarks.py bookmarks_export.json <vault> "书签栏/书签栏/电脑" &

# Large batches
python process_bookmarks.py bookmarks_export.json <vault> "书签栏/书签栏/GIS" &
python process_bookmarks.py bookmarks_export.json <vault> "书签栏/书签栏" &
```

Monitor via background task notifications.

### Step 7: Report and cleanup

After all batches complete:
1. Count notes per directory
2. Update master index with completion stats
3. Remove temp files: `bookmarks_export.json`, `process_bookmarks.py`, `bookmark_progress.json`
4. Report: total links, success/fail/skip per category, success rate

---

## Important notes

- **898 bookmarks ~30 min** on a typical connection. Warn the user.
- **~85-90% success rate** is normal — internal systems, dead pages, anti-bot barriers fail.
- **Resume is automatic** — `bookmark_progress.json` tracks every URL. Crashed mid-way? Just re-run.
- **Localhost/internal skipped** — `127.0.0.1`, `localhost`, `chrome://` are filtered.
- Process largest batches last so early progress is visible.
- Always confirm vault path and folder mapping before fetching.
