from pathlib import Path

import pytest

from mangafire import chapter_number, parse_reader, parse_title, title_url

FIX = Path(__file__).parent / "fixtures"
TITLE_HTML = (FIX / "title.html").read_text(encoding="utf-8")
CHAPTER_HTML = (FIX / "chapter.html").read_text(encoding="utf-8")
SLUG = "/title/418lo-infinite-evolution-starting-from-zero"


def test_parse_title_name():
    assert parse_title(TITLE_HTML)["title"] == "Infinite Evolution Starting from Zero"


def test_parse_title_chapters():
    chapters = parse_title(TITLE_HTML)["chapters"]
    assert len(chapters) == 20
    assert chapters[0] == {
        "url": f"https://mangafire.to{SLUG}/chapter/mk6jwdr",
        "label": "Ch. 151",
        "number": 151.0,
        "lang": "gb",
    }
    assert chapters[1]["number"] == 150.0


@pytest.mark.parametrize("label,expected", [
    ("Ch. 151", 151.0),
    ("Ch. 10.5", 10.5),
    ("Vol. 2 Ch. 7", 7.0),
    ("Chapter 3", 3.0),
    ("Oneshot", None),
])
def test_chapter_number(label, expected):
    assert chapter_number(label) == expected


def test_parse_reader_total_and_visible_pages():
    reader = parse_reader(CHAPTER_HTML)
    assert reader["total"] == 46
    assert sorted(reader["pages"]) == list(range(16, 27))
    assert reader["pages"][16].startswith("https://q73.mfcdn1.xyz/mf/")
    assert reader["pages"][16].endswith("/h/p.jpg")


@pytest.mark.parametrize("url", [
    f"https://mangafire.to{SLUG}",
    f"https://mangafire.to{SLUG}/chapter/mk6jwdr",
    f"https://www.mangafire.to{SLUG}?x=1",
])
def test_title_url_normalizes(url):
    assert title_url(url) == f"https://mangafire.to{SLUG}"


def test_title_url_rejects_other_sites():
    with pytest.raises(ValueError):
        title_url("https://example.com/title/abc")


from mangafire import with_cf_fallback


def test_cloudflare_check_skipped_when_page_works():
    calls = []
    assert with_cf_fallback(lambda cf: calls.append(cf) or True, log=lambda m: None)
    assert calls == [False]          # no 5 s Cloudflare probe


def test_cloudflare_check_used_only_after_a_failure():
    calls = []
    assert with_cf_fallback(lambda cf: calls.append(cf) or cf, log=lambda m: None)
    assert calls == [False, True]
