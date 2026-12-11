"""Choosing chapters and writing them to disk. No network code here."""
import re
import shutil
import zipfile
from pathlib import Path


def safe_name(text):
    return re.sub(r'[\s<>:"/\\|?*.]+', " ", text).strip()


def chapter_name(chapter):
    n = chapter["number"]
    if n is None:
        return safe_name(chapter["label"])
    whole, _, frac = f"{n:g}".partition(".")
    return f"Ch.{int(whole):03d}" + (f".{frac}" if frac else "")


def pick_chapters(chapters, lang, start=None, end=None):
    """Chapters in `lang` within [start, end], one per number, oldest first."""
    picked = {}
    for c in chapters:
        n = c["number"]
        if c["lang"] != lang or n is None:
            continue
        if (start is not None and n < start) or (end is not None and n > end):
            continue
        picked.setdefault(n, c)  # first listed translation wins
    return [picked[n] for n in sorted(picked)]


def chapter_path(manga_dir, name, fmt):
    return manga_dir / (f"{name}.cbz" if fmt == "cbz" else name)


def save_chapter(pages, manga_dir, name, fmt):
    """Write to a .part copy first and rename at the end, so a crash never leaves
    something that looks finished (that's what makes resuming safe)."""
    out = chapter_path(Path(manga_dir), name, fmt)
    out.parent.mkdir(parents=True, exist_ok=True)
    files = [(f"{i:03d}.jpg", data) for i, data in enumerate(pages, 1)]
    tmp = out.with_name(out.name + ".part")
    if fmt == "cbz":
        with zipfile.ZipFile(tmp, "w") as z:
            for fname, data in files:
                z.writestr(fname, data)
        tmp.replace(out)
    else:
        shutil.rmtree(tmp, ignore_errors=True)  # leftover from an interrupted run
        tmp.mkdir()
        for fname, data in files:
            (tmp / fname).write_bytes(data)
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)
    return out


def is_complete(manga_dir, name):
    """True if this chapter is already on disk in either format and not broken."""
    folder = Path(manga_dir) / name
    if folder.is_dir() and any(folder.iterdir()):
        return True
    cbz = Path(manga_dir) / f"{name}.cbz"
    try:
        with zipfile.ZipFile(cbz) as z:
            return bool(z.namelist())  # a cut-off zip has no central directory, so this fails
    except (OSError, zipfile.BadZipFile):
        return False
