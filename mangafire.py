"""mangafire.to: parse the rendered pages, and drive a browser to get them.

The site is a JS app whose API responses are encrypted, so we read the
rendered DOM like a person would, and keep
the image bytes the browser already downloaded while scrolling the reader.
"""
import re

from scrapling.parser import Selector

BASE = "https://mangafire.to"
TITLE_RE = re.compile(r"^https?://(?:www\.)?mangafire\.to(/title/[^/?#]+)")
NUMBER_RE = re.compile(r"\bCh(?:apter|\.)?\s*(\d+(?:\.\d+)?)", re.I)
FLAG_RE = re.compile(r"/w\d+/([a-z-]+)\.png")
PAGE_RE = re.compile(r"Page (\d+)")

MAX_LIST_PAGES = 200  # 20 chapters each
# Manga defaults to the paged (double-page) reader; pick "long strip" in the
# site's own reader settings so every title renders the same way.
STRIP_MODE_JS = """localStorage.setItem('mf24.reader-settings', JSON.stringify(
  {state: {manga: {reading_mode: 'strip'}, webtoon: {reading_mode: 'strip'}}, version: 1}))"""
# The reader adds its page slots progressively; it's ready when there are as many
# slots as its own "Page 1 of N" label says. Returns N then (0 = keep waiting).
READER_READY_JS = """() => {
  const label = document.querySelector('.reader-progress[aria-label*=" of "]')?.getAttribute('aria-label');
  const n = label ? parseInt(label.split(' of ')[1]) : 0;
  return n && document.querySelectorAll('div.reader-page').length >= n ? n : 0;
}"""
# No fixed waits anywhere: Scrapling's Cloudflare check alone idles ~5 s per page
# even when there is no challenge (mangafire normally shows none), so it's off and
# only switched on to retry a page that failed. Retries also go immediately.
SESSION_KWARGS = dict(headless=True, solve_cloudflare=False, timeout=60000, block_ads=True, retry_delay=0)


# ---------------------------------------------------------------- parsing

def title_url(url):
    m = TITLE_RE.match(url.strip())
    if not m:
        raise ValueError("Not a mangafire.to title or chapter URL")
    return BASE + m.group(1)


def chapter_number(label):
    m = NUMBER_RE.search(label)
    return float(m.group(1)) if m else None


def parse_title(html):
    page = Selector(html)
    h1 = page.css("h1.hero__title")
    chapters = []
    for a in page.css("div.chapter a.chapter__num"):
        label = a.css("span.chapter__label")[0].text.strip()
        flag = a.css("img.flag")
        m = FLAG_RE.search(flag[0].attrib.get("src", "")) if flag else None
        chapters.append({
            "url": BASE + a.attrib["href"],
            "label": label,
            "number": chapter_number(label),
            "lang": m.group(1) if m else "unknown",
        })
    return {"title": h1[0].text.strip() if h1 else "Unknown", "chapters": chapters}


def parse_reader(html):
    """Total page count, and {page number: image url} for pages currently rendered."""
    page = Selector(html)
    pages = {}
    for img in page.css("img.reader-page__image"):
        m = PAGE_RE.search(img.attrib.get("alt", ""))
        if m:
            pages[int(m.group(1))] = img.attrib["src"]
    return {"total": len(page.css("div.reader-page")), "pages": pages}


# ---------------------------------------------------------------- browser

def _session():
    from scrapling.fetchers import StealthySession  # heavy import, only when actually scraping
    return StealthySession(**SESSION_KWARGS)


def with_cf_fallback(attempt, log=print):
    """attempt(solve_cloudflare) -> success. Pay for the Cloudflare check only if needed."""
    if attempt(False):
        return True
    log("  page didn't load, retrying with the Cloudflare check")
    return attempt(True)


def fetch_title(url):
    """Title + every chapter, clicking through the paginated chapter list."""
    url = title_url(url)
    result = {"title": "Unknown", "chapters": []}

    def walk_pages(page):
        page.wait_for_selector("div.chapter a.chapter__num", timeout=30000)
        seen = set()
        for n in range(2, MAX_LIST_PAGES + 2):
            info = parse_title(page.content())
            result["title"] = info["title"]
            new = [c for c in info["chapters"] if c["url"] not in seen]
            if not new:
                break
            seen.update(c["url"] for c in new)
            result["chapters"] += new
            # numbered buttons, not "Next page": the arrow disappears near the end of the list
            nxt = page.locator("nav.pagination button.pagination__page").filter(
                has_text=re.compile(rf"^{n}$"))
            if not nxt.count():
                break
            first = info["chapters"][0]["url"].removeprefix(BASE)
            nxt.evaluate("b => b.click()")  # a real click lands on an invisible ad overlay
            try:
                page.wait_for_function(
                    "h => document.querySelector('div.chapter a.chapter__num')?.getAttribute('href') !== h",
                    arg=first, timeout=15000)
            except Exception:
                break  # list didn't change: that was the last page

    def attempt(cf):
        result["chapters"] = []
        s.fetch(url, page_action=walk_pages, solve_cloudflare=cf)
        return bool(result["chapters"])

    with _session() as s:
        with_cf_fallback(attempt)
    return result


def iter_chapter_pages(urls, log=print, progress=None):
    """Yield one list of image bytes per chapter URL (or None if it failed). One browser for all.
    progress(page_index, page_total, nbytes) is called as each page arrives."""
    with _session() as s:
        for url in urls:
            responses, out = {}, {}

            def setup(page):
                page.add_init_script(STRIP_MODE_JS)
                page.on("response", lambda r: responses.__setitem__(r.url, r)
                        if r.request.resource_type == "image" else None)

            def read_strip(page):
                try:
                    _read_strip(page)
                except Exception as e:  # scrapling swallows page_action errors; keep ours
                    out["error"] = e

            def _read_strip(page):
                total = page.wait_for_function(READER_READY_JS, timeout=30000).json_value()
                for i in range(total):  # strip is virtualized: only pages near the viewport have an <img>
                    page.locator(f'div.reader-page[data-index="{i}"]').scroll_into_view_if_needed()
                    img = page.locator(f'div.reader-page[data-index="{i}"] img.reader-page__image')
                    img.wait_for(timeout=30000)
                    page.wait_for_function("el => el.complete", arg=img.element_handle(), timeout=30000)
                    src = img.get_attribute("src")
                    resp = responses.get(src)
                    out[i] = resp.body() if resp else page.request.get(src, headers={"Referer": url}).body()
                    if progress:
                        progress(i, total, len(out[i]))
                out["total"] = total

            def attempt(cf):
                responses.clear()
                out.clear()
                s.fetch(url, page_setup=setup, page_action=read_strip, solve_cloudflare=cf)
                return "error" not in out

            try:
                with_cf_fallback(attempt, log)
                if "error" in out:
                    raise out["error"]
                total = out.pop("total")
                yield [out[i] for i in range(total)]
            except Exception as e:
                log(f"  failed {url}: {e}")
                yield None
