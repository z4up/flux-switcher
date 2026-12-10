"""Checks GitHub for a newer flux release. It only reads the public release list."""
import json
import urllib.request

VERSION = "1.1.0"
REPO = "z4up/flux-switcher"  # your GitHub username and repo name
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"


def _version_tuple(text):
    nums = []
    for piece in text.lstrip("vV").split(".")[:3]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        nums.append(int(digits or 0))
    return tuple(nums + [0] * (3 - len(nums)))


def latest():
    """Returns (version, release_page) when a newer release exists, otherwise None.
    Raises an error when GitHub can't be reached."""
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": f"flux/{VERSION}"})
    with urllib.request.urlopen(req, timeout=6) as r:
        data = json.loads(r.read().decode("utf-8"))
    tag = data.get("tag_name") or ""
    if not tag or _version_tuple(tag) <= _version_tuple(VERSION):
        return None
    return tag.lstrip("vV"), data.get("html_url") or PAGE
