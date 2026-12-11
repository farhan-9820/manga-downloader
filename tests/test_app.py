import queue

import pytest

import app as app_module
from library import save_chapter

URL = "https://mangafire.to/title/abc-test"
URL2 = "https://mangafire.to/title/xyz-other"
INFOS = {
    URL: {"title": "Test: Manga", "chapters": [
        {"label": "Ch. 2", "number": 2.0, "lang": "gb", "url": "c2"},
        {"label": "Ch. 1", "number": 1.0, "lang": "gb", "url": "c1"},
        {"label": "Ch. 1", "number": 1.0, "lang": "fr", "url": "c1-fr"},
    ]},
    URL2: {"title": "Other", "chapters": [
        {"label": "Ch. 1", "number": 1.0, "lang": "gb", "url": "o1"},
    ]},
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    fetched = []

    def fake_pages(urls, log, progress=None):
        for u in urls:
            fetched.append(u)
            if u == "c-bad":
                yield None
                continue
            pages = [f"{u}-p1".encode(), f"{u}-p2".encode()]
            for i, p in enumerate(pages):
                progress and progress(i, len(pages), len(p))
            yield pages

    monkeypatch.setattr(app_module, "MANGA_DIR", tmp_path / "Mangas")
    monkeypatch.setattr(app_module, "JOBS_FILE", tmp_path / "jobs.json")
    monkeypatch.setattr(app_module, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(app_module, "fetch_title", lambda url: INFOS[url])
    monkeypatch.setattr(app_module, "iter_chapter_pages", fake_pages)
    monkeypatch.setattr(app_module, "JOBS", {})
    monkeypatch.setattr(app_module, "QUEUE", queue.Queue())
    monkeypatch.setattr(app_module, "INFO", {})
    c = app_module.app.test_client()
    c.fetched = fetched
    c.mangas = tmp_path / "Mangas"
    return c


def drain():
    """Run queued jobs synchronously (instead of the background workers)."""
    while not app_module.QUEUE.empty():
        app_module.run_job(app_module.QUEUE.get())


def start(client, url=URL, **kw):
    client.post("/api/info", json={"url": url})
    body = {"url": url, "lang": "gb", "format": "folder"} | kw
    return client.post("/api/download", json=body)


def jobs(client):
    return client.get("/api/status").get_json()["jobs"]


def test_index_serves_page(client):
    assert b"<html" in client.get("/").data


def test_info_returns_title_chapters_languages_and_saved(client):
    save_chapter([b"x"], client.mangas / "Test Manga", "Ch.001", "folder")
    data = client.post("/api/info", json={"url": URL}).get_json()
    assert data["title"] == "Test: Manga"
    assert len(data["chapters"]) == 3
    assert data["langs"] == ["fr", "gb"]
    assert sorted(data["saved"]) == ["c1", "c1-fr"]


def test_info_rejects_non_mangafire_url(client):
    assert client.post("/api/info", json={"url": "https://example.com/x"}).status_code == 400


def test_download_requires_info_first(client):
    r = client.post("/api/download", json={"url": URL, "lang": "gb", "format": "folder"})
    assert r.status_code == 400


def test_download_queues_then_saves_chapters_with_progress(client):
    r = start(client, start=1, end=2)
    assert r.status_code == 202
    assert jobs(client)[0]["status"] == "queued"
    drain()
    job = jobs(client)[0]
    assert job["status"] == "finished"
    assert job["title"] == "Test: Manga"
    assert (job["done"], job["failed"], job["total"]) == (2, 0, 2)
    assert job["pages"] == 4 and job["bytes"] == len(b"c1-p1") * 4
    assert job["states"] == {"c1": "saved", "c2": "saved"}
    assert (client.mangas / "Test Manga" / "Ch.001" / "002.jpg").read_bytes() == b"c1-p2"


def test_several_series_can_be_queued(client):
    start(client, URL)
    assert start(client, URL2).status_code == 202
    drain()
    assert [j["status"] for j in jobs(client)] == ["finished", "finished"]
    assert (client.mangas / "Other" / "Ch.001").is_dir()


def test_resume_checks_disk_first_and_only_downloads_missing(client):
    save_chapter([b"x"], client.mangas / "Test Manga", "Ch.001", "cbz")
    start(client, format="cbz")
    drain()
    assert client.fetched == ["c2"]
    job = jobs(client)[0]
    assert job["done"] == 2 and job["states"]["c1"] == "saved"
    assert job["fetched"] == 1


def test_broken_chapter_on_disk_is_downloaded_again(client):
    (client.mangas / "Test Manga").mkdir(parents=True)
    (client.mangas / "Test Manga" / "Ch.001.cbz").write_bytes(b"cut off")
    start(client, format="cbz")
    drain()
    assert client.fetched == ["c1", "c2"]


def test_failed_chapter_is_reported(client):
    INFOS[URL]["chapters"].append({"label": "Ch. 3", "number": 3.0, "lang": "gb", "url": "c-bad"})
    try:
        start(client)
        drain()
    finally:
        INFOS[URL]["chapters"].pop()
    job = jobs(client)[0]
    assert job["states"]["c-bad"] == "failed"
    assert (job["done"], job["failed"]) == (2, 1)


def test_cancel_queued_job(client):
    start(client)
    job_id = jobs(client)[0]["id"]
    assert client.post(f"/api/jobs/{job_id}/cancel").status_code == 200
    drain()
    assert jobs(client)[0]["status"] == "cancelled"
    assert client.fetched == []


def test_unfinished_jobs_resume_after_restart(client, monkeypatch):
    start(client)                       # queued, then the app "closes"
    monkeypatch.setattr(app_module, "JOBS", {})
    monkeypatch.setattr(app_module, "QUEUE", queue.Queue())
    app_module.load_jobs()              # app starts again
    assert jobs(client)[0]["status"] == "queued"
    drain()
    assert jobs(client)[0]["status"] == "finished"
    assert (client.mangas / "Test Manga" / "Ch.002" / "001.jpg").exists()


def test_restart_resets_speed_counters(client, monkeypatch):
    start(client)
    app_module.JOBS[jobs(client)[0]["id"]].update(pages=9, bytes=999, fetched=3, started=1.0)
    app_module.save_jobs()
    monkeypatch.setattr(app_module, "JOBS", {})
    monkeypatch.setattr(app_module, "QUEUE", queue.Queue())
    app_module.load_jobs()
    job = jobs(client)[0]
    assert (job["pages"], job["bytes"], job["fetched"], job["started"]) == (0, 0, 0, None)


def test_clear_finished_keeps_active_jobs(client):
    start(client)
    drain()
    start(client, URL2)                 # still queued
    assert client.post("/api/jobs/clear").status_code == 200
    assert [j["title"] for j in jobs(client)] == ["Other"]


def test_events_stream_pushes_job_list(client):
    start(client)
    r = client.get("/api/events", buffered=False)
    assert r.mimetype == "text/event-stream"
    first = next(iter(r.response)).decode()
    assert first.startswith("data: ")
    import json
    data = json.loads(first.removeprefix("data: "))
    assert data["jobs"][0]["title"] == "Test: Manga"
    r.close()


def test_changes_wake_the_stream_without_polling(client):
    v = app_module.VERSION
    start(client)                       # queuing a job is a change
    assert app_module.VERSION > v


def test_download_folder_setting_is_saved_and_used(client, tmp_path, monkeypatch):
    new = tmp_path / "Elsewhere" / "Manga"
    r = client.post("/api/settings", json={"download_dir": str(new)})
    assert r.status_code == 200 and new.is_dir()
    assert client.get("/api/settings").get_json()["download_dir"] == str(new)
    start(client)
    drain()
    assert (new / "Test Manga" / "Ch.001" / "001.jpg").exists()
    monkeypatch.setattr(app_module, "MANGA_DIR", tmp_path / "x")
    app_module.load_settings()          # survives a restart
    assert app_module.MANGA_DIR == new


def test_download_folder_must_be_a_full_path(client):
    for bad in ["", "relative/dir"]:
        assert client.post("/api/settings", json={"download_dir": bad}).status_code == 400
