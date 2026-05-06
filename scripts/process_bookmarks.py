"""
Process Chrome bookmarks: fetch each URL, extract content, create Obsidian notes.

Usage:
    python process_bookmarks.py <bookmarks.json> <vault_path> [category...]

Fixes over v1:
    - UTF-8 enforced for all I/O (no GBK crashes on Windows)
    - Domain suffix in filenames to prevent collisions
    - All temp files in vault root, no /tmp dependency
    - Checkpoint/progress.json for resume after interruption
    - Better content extraction: article/main priority
    - Auto-tag generation from domain and content keywords
    - Summary excerpt in frontmatter
"""
import json
import os
import sys
import re
import time
import hashlib
from collections import defaultdict
from urllib.parse import urlparse

# 1. ENCODING FIX — force UTF-8 everywhere
os.environ['PYTHONIOENCODING'] = 'utf-8'
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'requests', 'beautifulsoup4', '-q'])
    import requests
    from bs4 import BeautifulSoup

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'
}
SKIP_DOMAINS = {'127.0.0.1', 'localhost'}
REQUEST_TIMEOUT = 20
CONTENT_MAX_LEN = 5000
EXCERPT_LEN = 300
RATE_LIMIT = 0.3  # seconds between requests


# ---------------------------------------------------------------------------
# 2. FILENAME COLLISION FIX — domain suffix
# ---------------------------------------------------------------------------
def sanitize_filename(name, url=''):
    """Create safe filename. Appends domain suffix to prevent collisions."""
    # Remove invalid chars
    name = re.sub(r'[<>:"/\\|?*]', '-', name)
    name = re.sub(r'\s+', ' ', name).strip()
    if len(name) > 80:
        name = name[:80]

    # 2a. Add domain suffix to prevent collisions
    if url:
        domain = urlparse(url).netloc.replace('www.', '').replace('.', '_')
        # trunk domain if too long
        if len(domain) > 30:
            parts = domain.split('_')
            domain = '_'.join(p for p in parts if len(p) > 2)[:2] or domain[:30]
        name = f"{name}_{domain}"

    return name.strip()


# ---------------------------------------------------------------------------
# 7. SUMMARY EXCERPT
# ---------------------------------------------------------------------------
def make_excerpt(text, max_len=EXCERPT_LEN):
    """First N chars of clean text as excerpt."""
    clean = re.sub(r'\s+', ' ', text).strip()
    if len(clean) <= max_len:
        return clean
    # Break at last space within limit
    cut = clean.rfind(' ', 0, max_len)
    return clean[:cut if cut > 0 else max_len] + '…'


# ---------------------------------------------------------------------------
# 6. BETTER CONTENT EXTRACTION — article/main priority
# ---------------------------------------------------------------------------
def extract_content(soup):
    """Extract main content: try article/main first, fallback to body."""
    # Priority targets
    for selector in ['article', 'main', '[role="main"]', '.post-content',
                     '.article-content', '.entry-content', '.content', '#content']:
        el = soup.select_one(selector)
        if el:
            return el

    # Fallback: remove noise from body copy
    body = soup.find('body')
    if not body:
        return soup

    for tag in body(['script', 'style', 'nav', 'footer', 'header',
                     'noscript', 'iframe', 'aside', '.sidebar', '.nav',
                     '.footer', '.header', '.menu', '.advertisement']):
        tag.decompose()

    return body


# ---------------------------------------------------------------------------
# 5. AUTO-CATEGORIZATION for unsorted bookmarks
# ---------------------------------------------------------------------------
DOMAIN_CATEGORIES = {
    'github.com': '03-Resources/开发工具',
    'gitee.com': '03-Resources/开发工具',
    'stackoverflow.com': '03-Resources/开发工具',
    'zhihu.com': '03-Resources/知识',
    'baidu.com': '03-Resources/知识',
    'wikipedia.org': '03-Resources/知识',
    'bilibili.com': '03-Resources/视频学习',
    'youtube.com': '03-Resources/视频学习',
    'mp.weixin.qq.com': '03-Resources/文章',
    'jianshu.com': '03-Resources/文章',
    'juejin.cn': '03-Resources/开发工具',
    'csdn.net': '03-Resources/开发工具',
    'runoob.com': '03-Resources/开发工具',
    'geeksforgeeks.org': '03-Resources/开发工具',
}

KEYWORD_CATEGORIES = {
    '旅游|景区|酒店|门票|攻略|旅行': '03-Resources/旅游',
    'GIS|地图|地理|遥感|ArcGIS|QGIS|坐标|空间': '03-Resources/GIS',
    'Python|Django|Flask|pip|pytest': '03-Resources/Python',
    'AI|人工智能|机器学习|深度学习|LLM|大模型': '03-Resources/AI',
    '政务|政府|党建|公务员|行政': '02-Areas/政务',
    '教育|学习|课程|考试|教材|培训': '03-Resources/学习',
    '电脑|系统|软件|驱动|装机|Windows|Linux': '03-Resources/电脑',
    '设计|素材|图片|PS|Photoshop|UI|配色': '03-Resources/设计',
    '林业|园林|植物|自然|生态|绿化': '02-Areas/规划',
}


def auto_categorize(name, url):
    """
    Suggest a vault folder for a bookmark based on domain and title keywords.
    Returns (suggested_dir, confidence: 'high'|'medium'|'low').
    """
    domain = urlparse(url).netloc.replace('www.', '')

    # Check domain patterns
    for pattern, target in DOMAIN_CATEGORIES.items():
        if pattern in domain:
            return target, 'high'

    # Check title keywords
    name_lower = name.lower()
    for pattern, target in KEYWORD_CATEGORIES.items():
        if re.search(pattern, name_lower):
            # Check confidence based on match specificity
            confidence = 'medium'
            if re.search(pattern.split('|')[0], name_lower):
                confidence = 'high'
            return target, confidence

    return '00-Inbox', 'low'


# ---------------------------------------------------------------------------
# CORE LOGIC
# ---------------------------------------------------------------------------
def fetch_page(url):
    """Fetch a page and return structured result."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT,
                           allow_redirects=True, verify=True)
        resp.encoding = resp.apparent_encoding or 'utf-8'
        soup = BeautifulSoup(resp.text, 'html.parser')

        title = soup.title.get_text(strip=True) if soup.title else ''

        desc = ''
        meta = soup.find('meta', attrs={'name': 'description'})
        if meta and meta.get('content'):
            desc = meta['content']

        # 6. Better content extraction
        content_el = extract_content(soup)
        text = content_el.get_text(separator='\n', strip=True)
        text = re.sub(r'\n{3,}', '\n\n', text)
        if len(text) > CONTENT_MAX_LEN:
            text = text[:CONTENT_MAX_LEN] + '\n\n... (truncated)'

        # 7. Auto excerpt
        excerpt = make_excerpt(text)

        # 5. Auto tags from content keywords
        tags = generate_tags(title, text, url)

        return {
            'success': True,
            'title': title,
            'description': desc,
            'excerpt': excerpt,
            'content': text,
            'tags': tags,
            'final_url': resp.url,  # after redirects
        }
    except Exception as e:
        return {'success': False, 'error': str(e)[:200]}


def generate_tags(title, text, url):
    """Generate relevant tags from content and URL."""
    tags = ['bookmark']
    domain = urlparse(url).netloc.replace('www.', '')

    # Domain-based tag
    main_domain = domain.split('.')[0] if '.' in domain else domain
    if main_domain and len(main_domain) > 1:
        tags.append(main_domain)

    # Keyword-based tags
    keyword_map = {
        'python': 'python', 'javascript': 'javascript', 'java': 'java',
        'GIS': 'gis', '地图': 'gis', '遥感': 'gis',
        '旅游': 'tourism', '景区': 'tourism',
        '政务': 'government', '党建': 'government',
        '教程': 'tutorial', '学习': 'learning', '课程': 'course',
        'AI': 'ai', '机器学习': 'ai', 'LLM': 'ai',
        '素材': 'resource', '模板': 'template',
        'Linux': 'linux', 'Windows': 'windows',
        '打印机': 'hardware', '驱动': 'driver',
    }
    combined = (title + ' ' + text[:1000]).lower()
    for key, tag in keyword_map.items():
        if key.lower() in combined and tag not in tags:
            tags.append(tag)

    return tags[:8]  # Max 8 tags


def create_note(bookmark, result, target_dir, vault):
    """Create an Obsidian note for a bookmark."""
    name = bookmark['name']
    url = bookmark['url']
    folder_path = bookmark.get('folder_path', '')

    # 2b. Domain-suffixed filename
    if result['success'] and result['title']:
        fname = sanitize_filename(result['title'], url)
    else:
        fname = sanitize_filename(name, url)

    if not fname:
        fname = urlparse(url).netloc.replace('.', '_')

    note_dir = os.path.join(vault, target_dir)
    os.makedirs(note_dir, exist_ok=True)
    note_path = os.path.join(note_dir, fname + '.md')

    tags = result.get('tags', ['bookmark'])
    tags.append(target_dir.split('/')[-1])

    date_str = time.strftime('%Y-%m-%d')

    lines = ['---']
    lines.append(f'title: "{name}"')
    lines.append(f'date: {date_str}')
    lines.append('type: bookmark')
    lines.append(f'url: "{url}"')
    if result.get('final_url') and result['final_url'] != url:
        lines.append(f'redirect_url: "{result["final_url"]}"')
    lines.append(f'tags: [{", ".join(tags)}]')
    lines.append('---')
    lines.append('')
    lines.append(f'# {name}')
    lines.append('')
    lines.append(f'**URL:** {url}')
    if folder_path:
        lines.append(f'**Source folder:** {folder_path}')
    lines.append(f'**Vault category:** {target_dir}')

    if result['success']:
        # 7. Summary excerpt
        if result.get('excerpt'):
            lines.append('')
            lines.append(f'> {result["excerpt"]}')

        if result.get('description') and result['description'] != result.get('excerpt', ''):
            lines.append('')
            lines.append(f'*{result["description"]}*')

        lines.append('')
        lines.append('## Content')
        lines.append('')
        lines.append(result['content'])
    else:
        lines.append('')
        lines.append(f'> ⚠️ Cannot fetch: {result["error"]}')
        lines.append('')
        lines.append('## Note')
        lines.append('')
        lines.append('This page could not be fetched automatically. Reasons:')
        lines.append('- Login-required internal system')
        lines.append('- Page no longer available')
        lines.append('- Anti-bot or CAPTCHA protection')

    lines.append('')
    lines.append('---')

    with open(note_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    return note_path


# ---------------------------------------------------------------------------
# 4. CHECKPOINT / RESUME
# ---------------------------------------------------------------------------
CHECKPOINT_FILE = 'bookmark_progress.json'


def load_checkpoint(vault):
    """Load progress for resume."""
    path = os.path.join(vault, CHECKPOINT_FILE)
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {'completed': {}, 'failed': {}, 'created_notes': []}


def save_checkpoint(vault, progress):
    """Save progress atomically."""
    path = os.path.join(vault, CHECKPOINT_FILE)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(progress, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def url_key(url):
    """Stable key for a URL (hash)."""
    return hashlib.md5(url.encode()).hexdigest()[:12]


def process_bookmarks(bookmarks, target_dir, vault, label='', auto_cat=False):
    """Process bookmarks with checkpoint/resume support."""
    progress = load_checkpoint(vault)
    total = len(bookmarks)
    success = 0
    failed = 0
    skipped = 0

    for i, bm in enumerate(bookmarks):
        url = bm['url']
        key = url_key(url)

        # 4. Resume: skip already processed
        if key in progress['completed']:
            skipped += 1
            continue
        if key in progress['failed']:
            skipped += 1
            continue

        parsed = urlparse(url)
        if parsed.hostname in SKIP_DOMAINS or parsed.scheme not in ('http', 'https'):
            failed += 1
            progress['failed'][key] = {'url': url, 'reason': 'skipped_domain'}
            save_checkpoint(vault, progress)
            continue

        # 5. Auto-categorization (for unsorted bookmarks)
        actual_dir = target_dir
        if auto_cat:
            suggested, confidence = auto_categorize(bm['name'], url)
            if confidence == 'high':
                actual_dir = suggested

        result = fetch_page(url)
        note_path = create_note(bm, result, actual_dir, vault)

        if result['success']:
            success += 1
            progress['completed'][key] = {
                'url': url,
                'name': bm['name'],
                'note': note_path,
                'category': actual_dir,
            }
        else:
            failed += 1
            progress['failed'][key] = {
                'url': url,
                'name': bm['name'],
                'error': result.get('error', 'unknown'),
            }

        progress['created_notes'].append(note_path)
        save_checkpoint(vault, progress)

        # Progress output (write to file to avoid encoding issues)
        if (i + 1) % 10 == 0:
            sys.stdout.write(f'  [{label}] {i+1}/{total} (ok:{success} fail:{failed} skip:{skipped})\n')
            sys.stdout.flush()

        time.sleep(RATE_LIMIT)

    sys.stdout.write(f'  [{label}] DONE: {total} total, {success} ok, {failed} failed, {skipped} skipped\n')
    sys.stdout.flush()
    return success, failed, skipped, progress


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Usage: python process_bookmarks.py <bookmarks.json> <vault_path> [category...]")
        print("  Omit category to process all, or specify Chrome folder paths.")
        sys.exit(1)

    bookmarks_file = sys.argv[1]
    vault = sys.argv[2]
    categories = sys.argv[3:] if len(sys.argv) > 3 else None

    with open(bookmarks_file, 'r', encoding='utf-8') as f:
        all_bookmarks = json.load(f)

    # Group by folder
    groups = defaultdict(list)
    for bm in all_bookmarks:
        groups[bm['folder_path']].append(bm)

    if categories:
        target_cats = [c for c in categories if c in groups]
    else:
        target_cats = sorted(groups.keys())

    total_ok = total_fail = total_skip = 0

    for cat in target_cats:
        bookmarks = groups[cat]
        label = cat.split('/')[-1] if '/' in cat else cat

        # Determine target directory from the vault structure
        # (This is set up by the calling SKILL.md workflow)
        target = os.environ.get(f'VAULT_DIR_{label}', '00-Inbox')

        # For the main bookmarks bar, enable auto-categorization
        auto = (label == '书签栏' or cat == '书签栏/书签栏')

        sys.stdout.write(f'\n[{label}]: {len(bookmarks)} bookmarks\n')
        sys.stdout.flush()

        ok, fail, skip, prog = process_bookmarks(bookmarks, target, vault, label, auto_cat=auto)
        total_ok += ok
        total_fail += fail
        total_skip += skip

    sys.stdout.write(f'\n=== DONE ===\n')
    sys.stdout.write(f'Total: {total_ok + total_fail + total_skip}, OK: {total_ok}, Failed: {total_fail}, Skipped: {total_skip}\n')
