import zipfile

from library import chapter_name, pick_chapters, safe_name, save_chapter

CHAPTERS = [  # site order: newest first, with a duplicate translation of 2
    {"label": "Ch. 3", "number": 3.0, "lang": "gb", "url": "u3"},
    {"label": "Ch. 2.5", "number": 2.5, "lang": "gb", "url": "u25"},
    {"label": "Ch. 2", "number": 2.0, "lang": "gb", "url": "u2"},
    {"label": "Ch. 2", "number": 2.0, "lang": "gb", "url": "u2-dupe"},
    {"label": "Ch. 2", "number": 2.0, "lang": "es", "url": "u2-es"},
    {"label": "Ch. 1", "number": 1.0, "lang": "gb", "url": "u1"},
]


def test_safe_name_strips_windows_illegal_chars():
    assert safe_name('Re:Zero? <Part 1> "a/b"|*.') == "Re Zero Part 1 a b"


def test_chapter_name_matches_existing_library_layout():
    assert chapter_name({"number": 4.0, "label": "Ch. 4"}) == "Ch.004"
    assert chapter_name({"number": 10.5, "label": "Ch. 10.5"}) == "Ch.010.5"
    assert chapter_name({"number": None, "label": "Oneshot"}) == "Oneshot"


def test_pick_chapters_filters_lang_range_dedupes_and_sorts_ascending():
    picked = pick_chapters(CHAPTERS, lang="gb", start=2, end=3)
    assert [c["url"] for c in picked] == ["u2", "u25", "u3"]


def test_pick_chapters_open_ended_range():
    assert [c["url"] for c in pick_chapters(CHAPTERS, "gb")] == ["u1", "u2", "u25", "u3"]


PAGES = [b"img-one", b"img-two"]


def test_save_chapter_as_folder(tmp_path):
    out = save_chapter(PAGES, tmp_path / "Manga", "Ch.001", "folder")
    assert out == tmp_path / "Manga" / "Ch.001"
    assert (out / "001.jpg").read_bytes() == b"img-one"
    assert (out / "002.jpg").read_bytes() == b"img-two"


def test_save_chapter_as_cbz(tmp_path):
    out = save_chapter(PAGES, tmp_path / "Manga", "Ch.001", "cbz")
    assert out == tmp_path / "Manga" / "Ch.001.cbz"
    with zipfile.ZipFile(out) as z:
        assert z.namelist() == ["001.jpg", "002.jpg"]
        assert z.read("002.jpg") == b"img-two"


# ---- resume safety: only complete chapters count as saved

from library import is_complete


def test_folder_save_leaves_no_partial_folder(tmp_path):
    save_chapter(PAGES, tmp_path, "Ch.001", "folder")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Ch.001"]


def test_folder_save_replaces_leftover_partial(tmp_path):
    (tmp_path / "Ch.001.part").mkdir()
    (tmp_path / "Ch.001.part" / "999.jpg").write_bytes(b"junk")
    out = save_chapter(PAGES, tmp_path, "Ch.001", "folder")
    assert sorted(p.name for p in out.iterdir()) == ["001.jpg", "002.jpg"]
    assert not (tmp_path / "Ch.001.part").exists()


def test_is_complete(tmp_path):
    assert not is_complete(tmp_path, "Ch.001")                     # missing
    (tmp_path / "Ch.001").mkdir()
    assert not is_complete(tmp_path, "Ch.001")                     # empty folder
    (tmp_path / "Ch.001" / "001.jpg").write_bytes(b"x")
    assert is_complete(tmp_path, "Ch.001")                         # folder with images
    (tmp_path / "Ch.002.cbz").write_bytes(b"not a zip")
    assert not is_complete(tmp_path, "Ch.002")                     # broken cbz
    save_chapter(PAGES, tmp_path, "Ch.003", "cbz")
    assert is_complete(tmp_path, "Ch.003")                         # good cbz
