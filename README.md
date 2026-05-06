# Bookmarks to Obsidian — Claude Code Skill

Import Chrome browser bookmarks into an Obsidian vault. Extracts all bookmarks,
fetches each URL's content, and creates structured markdown notes with frontmatter
organized by PARA folders (Inbox, Projects, Areas, Resources).

## What it does

1. Parses Chrome's `Bookmarks` JSON file
2. Maps bookmark folders to Obsidian's PARA structure
3. Fetches each URL, extracts title + meta description + page content
4. Creates individual `.md` notes with full Obsidian frontmatter
5. Generates MOC (Map of Content) index notes for each category
6. Creates a master index linking to all categories
7. Processes categories in parallel for speed (~898 bookmarks in ~20 min)

## Install

```bash
claude /plugin marketplace add <your-github-username>/bookmarks-to-obsidian
```

## Usage

In Claude Code:

```
/plugin install bookmarks-to-obsidian
/bookmarks-to-obsidian
```

Or just say: "整理我的Chrome收藏夹到Obsidian" / "Import my bookmarks into Obsidian"

## Requirements

- Python 3.9+ with `requests` and `beautifulsoup4` (auto-installed)
- Chrome browser (for bookmark extraction)
- An Obsidian vault

## Skill structure

```
skills/bookmarks-to-obsidian/
└── SKILL.md          # The skill definition and full workflow
```

## License

MIT
