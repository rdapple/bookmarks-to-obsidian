---
name: bookmarks-to-obsidian
description: Import Chrome bookmarks into an Obsidian vault — extract, fetch each URL, and create structured notes organized by PARA folders (Inbox, Projects, Areas, Resources). Use when the user asks to import, organize, or convert browser bookmarks/favorites into Obsidian notes.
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

Converts Chrome browser bookmarks into Obsidian notes, fetching each URL's content,
extracting page title/meta/text, and writing structured markdown notes with
frontmatter organized by PARA folders.

**Trigger phrases:** "整理收藏夹", "导入书签", "bookmarks to notes", "bookmark import", any request to convert browser favorites into Obsidian.

---

## Workflow

### Step 1: Discover vault structure

Ask the user for their Obsidian vault path, or check `E:\OB_Vault`. List the top-level
folders to understand the existing PARA (or custom) structure. Identify:
- Inbox / 00-Inbox
- Projects / 01-Projects
- Areas / 02-Areas
- Resources / 03-Resources
- Archives / 04-Archives

If the vault doesn't follow PARA, adapt to whatever folders exist.

### Step 2: Extract Chrome bookmarks

Chrome stores bookmarks at:
```
C:\Users\<user>\AppData\Local\Google\Chrome\User Data\Default\Bookmarks
```

Write a Python helper script to parse the JSON and extract all bookmarks with:
- `name`, `url`, `folder_path` (full hierarchy from Chrome's folder tree)

Save extracted bookmarks as `bookmarks_export.json` in the vault root.

**Then present the folder breakdown to the user for approval** before proceeding.
This is the key decision point — the user can adjust folder mappings before
hundreds of URLs get fetched.

### Step 3: Map to vault folders

Use these default folder mappings (adapt to the vault's actual structure):

| Chrome folder | Vault folder |
|---|---|
| Bookmarks bar (root / loose) | 00-Inbox |
| GIS | 03-Resources/GIS |
| Python / coding | 03-Resources/Python |
| Tourism / 旅游 | 03-Resources/旅游 |
| Government / 政务 | 02-Areas/政务 |
| Teaching / 家教 | 02-Areas/家教 |
| Planning / 规划 | 02-Areas/规划 |
| Computer / 电脑 | 03-Resources/电脑 |
| Learning / 学习 | 03-Resources/学习 |
| Resources / 素材 | 03-Resources/素材 |
| Project-specific folders | 01-Projects/<name> |
| Other / 其他 | 00-Inbox |

**Show the mapping to the user and let them adjust.** Each vault is different.

### Step 4: Generate index notes

For each category, create a **MOC (Map of Content) index note** in the target folder:
- Obsidian frontmatter with `title`, `date`, `type`, `tags`
- List of all bookmark links
- Navigation back to main index

Also create a **master index** at `03-Resources/Chrome书签总索引.md` with links to
all category index notes.

### Step 5: Fetch URLs and create content notes

Use the Python script pattern below. Install dependencies (`requests`, `beautifulsoup4`)
if needed. Process categories in **parallel background batches** for efficiency.

```python
"""Process bookmarks: fetch each URL, extract content, create Obsidian notes."""
import json, os, sys, re, time
from urllib.parse import urlparse

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'requests', 'beautifulsoup4', '-q'])
    import requests
    from bs4 import BeautifulSoup

VAULT = r'<VAULT_PATH>'  # Set dynamically
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
SKIP_DOMAINS = {'127.0.0.1', 'localhost'}

# Folder mapping — set dynamically based on vault structure
FOLDER_MAP = {}

def sanitize_filename(name):
    name = re.sub(r'[<>:"/\\|?*]', '-', name)
    return name[:100].strip()

def fetch_page(url):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
        resp.encoding = resp.apparent_encoding or 'utf-8'
        soup = BeautifulSoup(resp.text, 'html.parser')
        title = soup.title.get_text(strip=True) if soup.title else ''
        desc = ''
        meta = soup.find('meta', attrs={'name': 'description'})
        if meta and meta.get('content'):
            desc = meta['content']
        for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'noscript']):
            tag.decompose()
        text = soup.get_text(separator='\n', strip=True)
        text = re.sub(r'\n{3,}', '\n\n', text)
        if len(text) > 5000:
            text = text[:5000] + '\n\n... (truncated)'
        return {'success': True, 'title': title, 'description': desc, 'content': text}
    except Exception as e:
        return {'success': False, 'error': str(e)[:200]}

def create_note(bookmark, result, target_dir):
    name = bookmark['name']
    url = bookmark['url']
    folder_path = bookmark['folder_path']
    fname = sanitize_filename(result.get('title') or name) or urlparse(url).netloc.replace('.', '_')
    note_dir = os.path.join(VAULT, target_dir)
    os.makedirs(note_dir, exist_ok=True)
    note_path = os.path.join(note_dir, fname + '.md')
    
    lines = ['---']
    lines.append(f'title: "{name}"')
    lines.append('date: <TODAY>')
    lines.append('type: bookmark')
    lines.append(f'url: "{url}"')
    lines.append(f'tags: [bookmark, {target_dir.split("/")[-1]}]')
    lines.append('---\n')
    lines.append(f'# {name}\n')
    lines.append(f'**URL:** {url}')
    lines.append(f'**Folder:** {folder_path}\n')
    
    if result['success']:
        if result['description']:
            lines.append(f'> {result["description"]}\n')
        lines.append('## Content\n')
        lines.append(result['content'])
    else:
        lines.append(f'> Cannot fetch: {result["error"]}\n')
        lines.append('## Note\n')
        lines.append('This page could not be fetched. Possible reasons:')
        lines.append('- Login required / Page no longer exists / Anti-bot protection')
    
    lines.append('\n---')
    with open(note_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return note_path, result['success']

def process_bookmarks(bookmarks, target_dir, label):
    total = len(bookmarks)
    success = failed = 0
    for i, bm in enumerate(bookmarks):
        parsed = urlparse(bm['url'])
        if parsed.hostname in SKIP_DOMAINS or parsed.scheme not in ('http', 'https'):
            failed += 1
            continue
        result = fetch_page(bm['url'])
        _, ok = create_note(bm, result, target_dir)
        if ok: success += 1
        else: failed += 1
        if (i + 1) % 10 == 0:
            print(f'  [{label}] {i+1}/{total} (ok:{success} fail:{failed})')
        time.sleep(0.3)
    print(f'  [{label}] DONE: {total} total, {success} ok, {failed} failed')
    return success, failed
```

### Step 6: Parallel execution

Split categories across background Bash tasks so multiple categories process simultaneously:

```bash
# Small batch
python process_bookmarks.py "cat1" "cat2" ... &

# Large batches individually
python process_bookmarks.py "旅游" &
python process_bookmarks.py "电脑" &
python process_bookmarks.py "GIS" &
python process_bookmarks.py "主书签栏" &
```

Each background task writes output to the task system. Monitor via task notifications.

### Step 7: Report and cleanup

After all batches complete:
1. Count notes per directory
2. Update the master index with completion stats
3. Remove temp files (`bookmarks_export.json`, `process_bookmarks.py`)
4. Report summary: total links, success count, failure count, success rate per category

---

## Important notes

- **898 bookmarks takes ~30 min** to process on a typical connection. Warn the user.
- **Many URLs fail** — internal SaaS (lvji.cn, meituan), localhost services, dead pages,
  sites with strict anti-bot protection. This is expected. ~85-90% success rate is normal.
- **Filename collisions** — if two bookmarks produce the same title, they write to the
  same file. ~30 out of 900 may collide. Accept this — users can fix in Obsidian.
- **Skip localhost/internal** — `127.0.0.1`, `localhost`, `chrome://` URLs are skipped.
- The unsorted bookmarks bar (565+ items) is the largest batch. Process it last so
  smaller batches finish first and the user sees early progress.
- Always ask for the vault path and show the folder mapping before fetching URLs.
