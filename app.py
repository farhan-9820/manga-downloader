"""Local web UI: uv run app.py  ->  http://127.0.0.1:5000 (opens in your browser)

Downloads go into a queue worked by WORKERS background threads (one browser
each). The queue is saved to jobs.json, so closing the app mid-download and
starting it again picks up where it stopped. Before downloading, every chapter
is checked on disk and only missing or broken ones are fetched.
"""
import json
import queue
import sys
import threading
import time
import uuid
import webbrowser
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

from library import chapter_name, is_complete, pick_chapters, safe_name, save_chapter
from mangafire import fetch_title, iter_chapter_pages, title_url

HERE = Path(__file__).resolve().parent
MANGA_DIR = HERE / "Mangas"  # default; the download folder chosen in the UI lives in settings.json
JOBS_FILE = HERE / "jobs.json"
SETTINGS_FILE = HERE / "settings.json"
WORKERS = 2  # parallel downloads; each one runs its own browser

app = Flask(__name__)
INFO = {}    # title url -> fetched info, so /download doesn't re-scrape the chapter list
JOBS = {}    # job id -> job dict (insertion order = display order)
QUEUE = queue.Queue()
LOCK = threading.Lock()
CHANGED = threading.Condition()  # wakes /api/events the moment anything changes (no polling)
VERSION = 0


def changed():
    global VERSION
    with CHANGED:
        VERSION += 1
        CHANGED.notify_all()


# ------------------------------------------------------------------ pages

@app.get("/")
def index():
    return send_from_directory(HERE / "static", "index.html")


@app.get("/api/settings")
def get_settings():
    return jsonify(download_dir=str(MANGA_DIR))


@app.post("/api/settings")
def set_settings():
    global MANGA_DIR
    raw = (request.json or {}).get("download_dir", "").strip().strip('"')
    path = Path(raw).expanduser()
    if not raw or not path.is_absolute():
        return jsonify(error="Enter a full folder path, like D:\\Manga"), 400
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return jsonify(error=f"Can't use that folder: {e.strerror or e}"), 400
    MANGA_DIR = path
    SETTINGS_FILE.write_text(json.dumps({"download_dir": str(path)}, indent=2), encoding="utf-8")
    return jsonify(download_dir=str(path))


def load_settings():
    global MANGA_DIR
    if SETTINGS_FILE.exists():
        MANGA_DIR = Path(json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))["download_dir"])


@app.post("/api/info")
def info():
    try:
        url = title_url(request.json.get("url", ""))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    INFO[url] = fetch_title(url)
    chapters = INFO[url]["chapters"]
    manga_dir = MANGA_DIR / safe_name(INFO[url]["title"])
    saved = [c["url"] for c in chapters if is_complete(manga_dir, chapter_name(c))]
    langs = sorted({c["lang"] for c in chapters})
    return jsonify(INFO[url] | {"url": url, "langs": langs, "saved": saved})


@app.post("/api/download")
def download():
    body = request.json
    try:
        url = title_url(body.get("url", ""))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if url not in INFO:
        return jsonify(error="Load the chapter list first"), 400

    chapters = pick_chapters(INFO[url]["chapters"], body.get("lang", "gb"), body.get("start"), body.get("end"))
    job = {
        "id": uuid.uuid4().hex[:8], "url": url, "title": INFO[url]["title"],
        "dir": str(MANGA_DIR / safe_name(INFO[url]["title"])),
        "format": "cbz" if body.get("format") == "cbz" else "folder",
        "chapters": chapters, "states": {c["url"]: "queued" for c in chapters},
        "status": "queued", "created": time.time(), "ended": None,
        "current": None, "page": 0, "page_total": 0, "log": [], **fresh_counters(),
    }
    with LOCK:
        JOBS[job["id"]] = job
    save_jobs()
    QUEUE.put(job)
    return jsonify(id=job["id"]), 202


def fresh_counters():
    return {"pages": 0, "bytes": 0, "fetched": 0, "started": None}


@app.post("/api/jobs/clear")
def clear_finished():
    with LOCK:
        for job_id in [i for i, j in JOBS.items() if j["status"] not in ("queued", "running")]:
            del JOBS[job_id]
    save_jobs()
    return jsonify(ok=True)


@app.post("/api/jobs/<job_id>/cancel")
def cancel(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="No such download"), 404
    job["cancel"] = True
    if job["status"] == "queued":
        job["status"] = "cancelled"
    save_jobs()
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify(snapshot())


@app.get("/api/events")
def events():
    """Server-sent events: one message per change, pushed as it happens."""
    def stream():
        seen = -1
        while True:
            with CHANGED:  # blocks until something changes; 15 s is only a keep-alive
                CHANGED.wait_for(lambda: VERSION != seen, timeout=15)
                seen = VERSION
            yield f"data: {json.dumps(snapshot())}\n\n"
    return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})


def snapshot():
    with LOCK:
        jobs = [public(j) for j in JOBS.values()]
    return {"jobs": jobs, "now": time.time()}


def public(job):
    states = list(job["states"].values())
    return {k: v for k, v in job.items() if k not in ("chapters", "log", "cancel")} | {
        "total": len(states), "done": states.count("saved"), "failed": states.count("failed"),
        "log": job["log"][-200:],
    }


# ------------------------------------------------------------------ worker

def run_job(job):
    if job["status"] == "cancelled":
        return
    log = job["log"].append
    job.update(status="running", started=job["started"] or time.time(), ended=None)
    manga_dir = Path(job["dir"])

    # resume: check the disk first, then download only what's missing or broken
    for c in job["chapters"]:
        job["states"][c["url"]] = "saved" if is_complete(manga_dir, chapter_name(c)) else "queued"
    todo = [c for c in job["chapters"] if job["states"][c["url"]] == "queued"]
    log(f"{len(job['chapters']) - len(todo)} of {len(job['chapters'])} chapters already on disk")
    save_jobs()

    def progress(i, total, nbytes):
        job.update(page=i + 1, page_total=total)
        job["pages"] += 1
        job["bytes"] += nbytes
        changed()

    pages_iter = iter_chapter_pages([c["url"] for c in todo], log, progress)
    try:
        for c in todo:
            if job.get("cancel"):
                job["status"] = "cancelled"
                break
            name = chapter_name(c)
            job.update(current=c["number"], page=0, page_total=0)
            job["states"][c["url"]] = "downloading"
            changed()
            pages = next(pages_iter)
            if pages:
                save_chapter(pages, manga_dir, name, job["format"])
                job["states"][c["url"]] = "saved"
                job["fetched"] += 1
                log(f"saved {name} ({len(pages)} pages)")
            else:
                job["states"][c["url"]] = "failed"
                log(f"failed {name}")
            save_jobs()
        else:
            job["status"] = "finished"
    except Exception as e:
        job["status"] = "error"
        log(f"error: {e}")
    finally:
        pages_iter.close()  # shuts the browser
        job.update(current=None, ended=time.time())
        save_jobs()


def worker():
    while True:
        run_job(QUEUE.get())


# ------------------------------------------------------------------ persistence

def save_jobs():
    with LOCK:
        data = json.dumps(list(JOBS.values()), default=str)
    tmp = JOBS_FILE.with_suffix(".tmp")
    tmp.write_text(data, encoding="utf-8")
    tmp.replace(JOBS_FILE)
    changed()


def load_jobs():
    """Bring back the download list; anything unfinished goes back in the queue."""
    if not JOBS_FILE.exists():
        return
    for job in json.loads(JOBS_FILE.read_text(encoding="utf-8")):
        if job["status"] in ("queued", "running"):
            job.update(status="queued", current=None, **fresh_counters())  # speed restarts from zero
            QUEUE.put(job)
        JOBS[job["id"]] = job


if __name__ == "__main__":
    load_settings()
    load_jobs()
    for _ in range(WORKERS):
        threading.Thread(target=worker, daemon=True).start()
    print(f"Manga Downloader: http://127.0.0.1:5000  (saving to {MANGA_DIR})")
    if "--no-browser" not in sys.argv:
        threading.Timer(1, webbrowser.open, ["http://127.0.0.1:5000"]).start()
    app.run(host="127.0.0.1", port=5000, threaded=True)  # localhost only
