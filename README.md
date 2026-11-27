<p align="center"><img src="assets/lunitiai.png" width="96" alt="lunitiAI logo"></p>

<h1 align="center">lunitiAI</h1>
<p align="center"><b>An AI helper that does repetitive work on your Windows computer, shows you every step, and asks before anything important.</b></p>

---

Describe a job in plain words ("every evening, sort my Downloads folder by file type and ask me first") and lunitiAI turns it
into a short **recipe** you can read, change and switch on. It runs the recipe in the background, shows each step as it
happens, stops for your OK before anything that matters, and keeps a plain-language record of everything it did.
You can stop it at any moment and undo the changes it made to your files.

## Download (Windows 10 / 11)

1. Go to this repository's **[Releases](../../releases/latest)** page and download **`lunitiAI-windows.zip`**.
2. Unzip it and double-click **`lunitiAI.exe`**. lunitiAI opens in your web browser.
   *(Windows may say "Windows protected your PC" because the app isn't code-signed yet: click **More info → Run anyway**.)*
3. In **Access & settings**, connect an AI service (Groq and OpenRouter have free accounts) by pasting your own key.
4. Add the folders and websites lunitiAI may use, then describe your first automation on Home.

No Python, Node or other installs needed. Microsoft Edge (built into Windows) is used for web steps.

## What it can do

| | |
|---|---|
| **Files** | Look at and read files (text, CSV, Markdown, PDF), sort them into folders by type or by the AI's choice, save new text files. |
| **Web** | Read pages, check a page for changes since last time, fill in web forms. |
| **AI** | Summarise, classify, extract and draft text inside any recipe. |
| **Triggers** | When you press Run, on a schedule, or when a new file appears in a folder. |
| **Describe it** | Type what you want; the AI drafts a recipe that opens switched off for you to check. |

## Safety, by design

* **You choose what it can touch.** Only folders and websites you add. System folders can never be added.
* **Nothing destructive.** Never deletes or overwrites files; every change can be undone.
* **Asks first.** Sorting shows its plan before moving anything; every web form waits for your OK with a screenshot.
* **Never** types passwords or payment details, downloads files, or opens pop-ups.
* **Stop everything** stops all work at once and pauses schedules until you resume.
* **Its own browser profile**: it never sees your bookmarks, logins or cookies. Every page load and redirect is checked
  against your allowed list before the browser contacts the site.
* **Private.** Runs on your computer only (127.0.0.1); other websites can't send it commands. Your AI key is kept in
  Windows Credential Manager. Your data stays in `%LOCALAPPDATA%\lunitiAI`.

## For developers

```powershell
python -m pip install -r requirements.txt
cd ui; npm install; npm run build; cd ..
python -m uvicorn agent.main:app --host 127.0.0.1 --port 8100   # then open http://127.0.0.1:8100
python -m pytest -q                                              # 62 tests (fake AI; web tests use local Edge)
powershell -ExecutionPolicy Bypass -File .\build.ps1             # builds release\lunitiAI-windows.zip
```

* `agent/` Python engine (FastAPI, SQLite): permissions guard, file tools with undo, guarded Edge browser
  (Playwright), background runner, triggers, sentence-to-recipe drafting.
* `ui/` React + TypeScript + Tailwind interface ("Marble" design system: see [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md)).
* Vision and roadmap: [docs/PLAN.md](docs/PLAN.md).

## Status

Draft one. Built and tested: background automations, folder permissions, file sorting with undo, schedules and
folder watching, web reading, change detection and form filling with mandatory approval. Not yet: email,
desktop-app control, logging in to websites, a system-tray app, code signing.
