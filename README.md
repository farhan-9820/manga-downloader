<div align="center">

<img src="docs/banner.png" alt="Manga Downloader" width="100%">

### Paste a link. Pick your chapters. Read offline.

A slick local web app that downloads manga from **mangafire.to** as image folders or `.cbz` files,<br>
with a resumable background queue and live progress you can actually watch.

[![Tests](https://img.shields.io/github/actions/workflow/status/farhan-9820/manga-downloader/tests.yml?style=for-the-badge&label=tests&logo=githubactions&logoColor=white)](https://github.com/farhan-9820/manga-downloader/actions)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3-000000?style=for-the-badge&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![uv](https://img.shields.io/badge/uv-ready-DE5FE9?style=for-the-badge&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![Platform](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-E4007F?style=for-the-badge)](#-setup)
[![License: MIT](https://img.shields.io/badge/License-MIT-FFE600?style=for-the-badge&labelColor=000)](LICENSE)

[**Features**](#-features) · [**Screenshots**](#-screenshots) · [**Setup**](#-setup) · [**How to use**](#-how-to-use) · [**Troubleshooting**](#-troubleshooting)

</div>

---

## ✨ Features

- 🧩 **Pick chapters visually.** Every chapter is a tile. Click one to start a range and another to end it, or press *Select missing* to grab everything you don't have yet.
- 📁 **Choose where it saves.** Set the download folder from the folder button in the top corner. It's remembered between runs.
- 📦 **Image folders or CBZ.** Save each chapter as a folder of `001.jpg, 002.jpg, …` or as a single `.cbz` archive.
- ⚡ **Background queue.** Queue several series at once; two download at the same time. You can keep browsing while they run.
- 🔁 **Resumes after a restart.** The queue is saved to disk. Close the app mid-download, start it again, and it carries on. Chapters already on disk are skipped, and half-written ones are fetched again.
- 📈 **Live progress.** Per-chapter progress bar, speed graph, pages per minute, time left and a log, pushed live from the server.
- 🌐 **Language choice.** Pick any translation the site offers for that series.
- 🌗 **Light and dark theme.**

## 📸 Screenshots

![Home screen](docs/home.png)

| Chapter picker | Download progress |
|---|---|
| ![Chapter grid](docs/chapters.png) | ![Download progress](docs/downloads.png) |

| Download folder setting | Dark theme |
|---|---|
| ![Settings](docs/settings.png) | ![Dark theme](docs/dark.png) |

## 🧰 Requirements

- Windows, macOS or Linux
- [uv](https://docs.astral.sh/uv/) (it installs the right Python, 3.11+, for you)
- About 1 GB of disk space for the headless browser the scraper uses

## 🚀 Setup

1. **Install uv** (skip if you already have it).

   Windows (PowerShell):
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
   macOS / Linux:
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. **Get the code.**
   ```bash
   git clone https://github.com/farhan-9820/manga-downloader.git
   cd manga-downloader
   ```

3. **Install the dependencies and the browser** (one time only).
   ```bash
   uv sync
   uv run scrapling install
   ```

4. **Start the app.**
   ```bash
   uv run app.py
   ```
   Your browser opens at <http://127.0.0.1:5000>. Keep the terminal window open while you use it; close it (or press `Ctrl+C`) to stop.

   Add `--no-browser` if you don't want a browser tab to open automatically.

## 📖 How to use

1. Click the **folder button** (top right) and enter where downloads should go, for example `D:\Manga` or `/home/you/Manga`. By default they go into a `Mangas` folder next to `app.py`.
2. Open a series on mangafire.to and copy its link. A chapter link works too.
3. Paste it into the box and press **Load chapters**. It takes a few seconds because a real browser opens the page in the background.
4. Choose the language and the format (**Image folders** or **CBZ**).
5. Click the first chapter you want, then the last one. Black tiles are already on disk.
6. Press **Download**. Progress appears under *Downloads*. You can paste another series right away.

Files are laid out like this:

```
<your download folder>/
└── Series Name/
    ├── Ch.001/          (image folders)
    │   ├── 001.jpg
    │   └── 002.jpg
    └── Ch.002.cbz       (CBZ)
```

## 🛠 Troubleshooting

| Problem | Fix |
|---|---|
| `Load chapters` fails or hangs | Check the link opens in your own browser. If the site is down or changed its layout, the scraper can't read it. |
| Error about a missing browser executable | Run `uv run scrapling install` again. |
| A chapter shows as **Failed** | Select it again and press Download. Only missing chapters are fetched. |
| Port 5000 is already in use | Close the other program using it, or change `port=5000` at the bottom of `app.py`. |
| Downloads are slow | Each download runs its own browser. Change `WORKERS` in `app.py` to run more at once (uses more memory). |

## 🧪 Running the tests

```bash
uv run pytest
```

The tests use saved copies of the site's pages, so they don't need the internet.

## ⚙️ How it works

mangafire.to is a JavaScript app with encrypted API responses, so instead of calling an API the app drives a headless browser ([Scrapling](https://github.com/D4Vinci/Scrapling)), reads the rendered page, scrolls through the chapter reader and keeps the images the browser has already downloaded. A [Flask](https://flask.palletsprojects.com/) server serves the single-page UI in `static/index.html` and streams progress to it with server-sent events.

| File | What it does |
|---|---|
| `app.py` | Web server, download queue, saving and resuming jobs, settings |
| `mangafire.py` | Reading the site: chapter list, reader pages, images |
| `library.py` | Choosing chapters and writing them to disk (folders / CBZ) |
| `static/index.html` | The whole UI |
| `tests/` | Tests, with saved site pages in `tests/fixtures/` |

Your local data stays out of git: `settings.json` (download folder), `jobs.json` (the queue) and `Mangas/`.

## ⚠️ Disclaimer

This project is for personal use and learning. It is not affiliated with mangafire.to. Manga is copyrighted by its creators and publishers; only download what you have the right to, and support official releases where you can. Site changes can break the scraper at any time.

## 📄 License

[MIT](LICENSE) © farhan-9820

<div align="center"><sub>Made for reading offline. つづく!</sub></div>
