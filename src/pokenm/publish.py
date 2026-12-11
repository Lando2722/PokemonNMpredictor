"""Publish site/ to the gh-pages branch (GitHub Pages).

Uses a git worktree at data/gh-pages (gitignored) so the main branch never carries the
generated data. Each publish replaces the branch contents with the current site/ and pushes.
Note: this makes the site PUBLIC at https://<user>.github.io/<repo>/.
"""
from __future__ import annotations

import datetime as dt
import shutil
import subprocess

from .paths import DATA, ROOT
from .site import SITE

BRANCH = "gh-pages"
WT = DATA / "gh-pages"


def _git(*args, cwd=ROOT, check=True):
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True)


def _ensure_worktree():
    if (WT / ".git").exists():
        return
    _git("worktree", "prune")
    remote = _git("ls-remote", "--heads", "origin", BRANCH).stdout.strip()
    local = _git("rev-parse", "--verify", "--quiet", BRANCH, check=False).returncode == 0
    if remote:
        _git("fetch", "origin", BRANCH)
        if local:
            _git("worktree", "add", str(WT), BRANCH)
        else:
            _git("worktree", "add", "-b", BRANCH, str(WT), f"origin/{BRANCH}")
    elif local:
        _git("worktree", "add", str(WT), BRANCH)
    else:  # first publish: empty orphan branch
        _git("worktree", "add", "--detach", str(WT))
        _git("checkout", "--orphan", BRANCH, cwd=WT)
        _git("rm", "-rf", "--quiet", ".", cwd=WT, check=False)


def publish(message: str | None = None) -> str:
    if not (SITE / "data" / "cards.json").exists():
        raise RuntimeError("No site data yet: run `pokenm site` first.")
    _ensure_worktree()
    for p in WT.iterdir():  # replace contents, keep .git
        if p.name == ".git":
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    shutil.copytree(SITE, WT, dirs_exist_ok=True)
    (WT / ".nojekyll").write_text("")  # serve files as-is
    # cache-bust: browsers otherwise keep an old app.js/styles.css for a while after a publish
    import time
    stamp = time.strftime("%Y%m%d%H%M%S")
    idx = WT / "index.html"
    html = idx.read_text().replace('href="styles.css"', f'href="styles.css?v={stamp}"').replace('src="app.js"', f'src="app.js?v={stamp}"')
    idx.write_text(html)
    _git("add", "-A", cwd=WT)
    if not _git("status", "--porcelain", cwd=WT).stdout.strip():
        return "Nothing changed; site already up to date."
    _git("commit", "-q", "-m", message or f"Publish site data {dt.date.today().isoformat()}", cwd=WT)
    _git("push", "-q", "-u", "origin", BRANCH, cwd=WT)
    url = _git("remote", "get-url", "origin").stdout.strip()
    owner_repo = url.rstrip("/").removesuffix(".git").split("github.com")[-1].lstrip(":/")
    owner, repo = owner_repo.split("/", 1)
    return f"Published to branch {BRANCH}: https://{owner.lower()}.github.io/{repo}/"
