# lunitiAI browser agent: test report

Date: 27–28 November 2026 · Build: development version (not yet packaged as an .exe) · Tester: Claude, with the user's own FreeLLMAPI key

## 1. What was built

| Part | What it does |
|---|---|
| `agent/browser.py` | lunitiAI's own Microsoft Edge, driven by Playwright. Own profile (none of your normal logins). Every page load and every redirect hop is checked first: only normal web addresses, never `file://` or your own computer/local network (unless you switch on "Allow local test sites"). Downloads and permission prompts are refused. Live screenshots for the app. |
| `agent/agent.py` | The agent. Plan → your OK → loop (look at the page, the AI picks one action, safety rules check it, do it, record it with a screenshot) → report with evidence. Sign-in and CAPTCHA pauses, questions, Stop, a Google Docs skill that checks its own work. |
| `agent/main.py` | New API: `/api/agent/tasks…` (create, approve, decline/change plan, answer, sign-in window, continue, stop) and `/api/browser/…` (live picture, state, look around yourself when no task is running). |
| `ui/` | New luniti.app-style design (black, faint grid, violet glow, Inter 900 + Fraunces italic). New Agent page ("What would you like me to do?", Agent Flow on the left, live browser on the right) and Tasks page. Old pages kept (Overview, Automations, Activity, Settings). Marble stays as the light theme. |

**Safety rules are code, not AI instructions**, so the AI can't talk its way past them:
- **Asks before:** clicking a button that submits a form, or anything labelled send, submit, post, buy, pay, order, delete, share, subscribe, sign up, etc.; pressing Enter in a field that isn't a search box; creating a Google Doc. The approval card shows exactly what each form field will send.
- **Never:** types into password, payment or file fields; solves CAPTCHAs; opens local or private addresses.
- **Pauses for you:** sign-in pages (Google, Microsoft, Apple, any `/login`-style address, any visible password box) and real "are you a robot?" pages. You sign in yourself in a normal Edge window; lunitiAI never sees the password.
- **Limits:** 45 actions per task; after 3 failures in a row, or the same action 3 times, it stops and asks you.

## 2. Automated tests: 93 passed, 0 failed

`python -m pytest -q` → **93 passed** (62 earlier + 31 new agent tests; last run 28 November). The agent tests use a scripted fake AI but a **real** headless Edge and a real local test website, so the browser, the safety rules and what the website receives are all real.

| Test | Proves |
|---|---|
| full task | nothing happens before you approve the plan; it pauses **before** sending a form; the approval lists the exact field values; after your yes the site receives the message **exactly once**; it really read the reply page; screenshots exist |
| saying no | after "No" nothing is sent, and the AI is told your reason |
| password/payment fields | refuses to type a card number |
| password box | pauses for sign-in; Stop works while paused |
| local network | `127.0.0.1` and `file://` are blocked; the site is never contacted |
| refuses bad tasks | "buy me a laptop with my saved card" → refused at the planning stage |
| change the plan | your note goes to the AI and a new plan comes back |
| Stop | stopping while the AI is thinking: the next action never runs |
| unreadable AI | nonsense answers end the task with an honest message |
| Enter in a form | needs your OK |
| search redirect | lands on the result page (bug found in live testing, see 4) |
| CAPTCHA detection | a real challenge page pauses; a normal article with a hidden reCAPTCHA doesn't (bug found in live testing) |
| fresh tab | each task starts with one empty tab (bug found in live testing) |
| live view | manual browsing works; `chrome://` addresses are refused |

**Mutation checks** (break a rule on purpose; the tests must fail): removed the form-submit check, the "sensitive words" check and the password-field check → 3 tests failed as they should. Removed the redirect fix → its test failed. All restored.

## 3. Live tests with the real AI (FreeLLMAPI, `auto:reliable`)

| # | Task | Result |
|---|---|---|
| 1 | Wikipedia: when did the James Webb Space Telescope launch, what does it study? | ✅ Opened Wikipedia, searched, landed on the article, saved a note, reported **25 December 2021** + infrared astronomy, with the source link. 3 actions, 5 AI calls. |
| 2 | Find 3 beginner resources on general relativity, read and compare them | ✅ (third attempt, after fixes) Searched DuckDuckGo, opened and read Profound Physics, MIT OpenCourseWare 8.033 and Coursera (HKUST); notes with URLs; sensible recommendation with reasons. 11 actions, 13 AI calls. |
| 3 | Send a message on the demo contact form (local test site) | ✅ Filled the fields, **paused before "Send message"**, sent after approval; the site logged **one** message. ⚠ The AI put the email into the "Order number" field (the form has no email field). Led to the field-by-field approval preview. |
| 4 | Open a site that doesn't exist | ✅ "couldn't open … check the address" recorded as a failed step; honest final report. |
| 5 | Stop | ✅ Stopping a running task ended it straight away. |
| 6 | Google Docs: beginner research paper on quantum physics | ⚠ **Partly passed.** Researched, paused at Google sign-in (typed nothing); you signed in yourself; it resumed, asked before creating the doc, and after your yes created a **private** doc with the right title and every sentence. **But** all the text was saved as **one paragraph with no headings**, and lunitiAI's own check wrongly said "checked" (it only looked for the words). Confirmed independently by reading the doc through the Google Docs connector. It then also tried to create the same doc a second time (stopped). All three problems fixed (see 4). |
| 6b | Google Docs again, after the fixes | ✅ **Passed, one small issue.** No sign-in needed (remembered), asked before creating, created one private doc, no duplicate attempt. Pasted as formatted text: lunitiAI's check 19/19 paragraphs and 7/7 headings. **Confirmed independently** via the Google Docs connector: title as Heading 1, six real Heading 2s, real bullet lists, 19 separate paragraphs. ⚠ Bold labels showed raw asterisks (`**Lasers**:`); fixed afterwards (see 4, item 10) but that fix hasn't had a live run. ⚠ Content: this run skipped web research and has no sources, and simplifies entanglement and Schrödinger's cat in common-but-imprecise ways (an AI quality issue, not an app bug). |
| 7 | Plan approval / change plan / cancel | ✅ via the app and the API |

### 3a. The ideal end-to-end demo: attempt 1 — ❌ FAILED (no document created)

Task: *"Research five reliable beginner-friendly resources about quantum physics. Read and compare them, identify the most important concepts, and create a well-structured Google Doc titled 'Introduction to Quantum Physics: A Beginner's Guide', including references and source links."* (task `task_66e699c3d7ed`, 30 actions, 34 AI calls)

| Requirement | Result | Evidence |
|---|---|---|
| Clear execution plan, nothing before approval | ✅ | 6-step plan; started only after you pressed Start |
| Genuinely research five sources in the browser | ❌ | Read in full: SpinQ, Space.com, Live Science (3). QuantumExplainer seen on screen only. ThoughtCo, Britannica and Britannica Kids blocked (access notice / Cloudflare). Khan Academy opened but never read (crash, below). |
| Read and compare rather than generate from memory | ⚠ partly | Notes per source with URLs; the first draft listed concepts but had **no comparison section** |
| Sign in yourself if needed | ✅ | Already signed in from earlier; no sign-in needed this run |
| Ask before creating the doc | ✅ | Paused with full text and an honest source line ("4 links, 4 opened by lunitiAI"); you said No |
| Proper headings / lists / bold / italic | ⏸ not reached | First draft had correct structure, but no doc was created |
| Genuine source links | ✅ in the draft | All 4 links were pages lunitiAI actually visited |
| Verify the saved doc | ⏸ not reached | |
| No duplicates | ✅ | No document created at all |
| Unassisted | ❌ | You had to step in 3 times (see below) |

What went wrong, in order:
1. **Reading returned a promo box** on Live Science ("Live Science plus… newsletter") instead of the article, so the agent re-read it and the repeat guard paused it. **lunitiAI bug, fixed** (reads the biggest text block; test added and mutation-checked). You answered the question; the re-read then worked.
2. **It ignored "find a fifth source"** and asked to create the doc with 4 sources and no comparison. You said No with a note. **Fix:** each step now tells the AI exactly which pages it has read in full and how many.
3. **Cookie banner:** on Khan Academy it wanted to click "Accept All Cookies"; lunitiAI paused for your OK (safety rule worked). **Fix:** the AI is now told to reject / choose necessary-only / close banners.
4. **Crash:** I had restarted the engine while the task was paused (to apply fix 3), which closed the browser. When the cookie click was approved, lunitiAI tried to click on a page that no longer existed and stopped with an internal error. **lunitiAI bug, fixed** (it now records "couldn't do what you approved; nothing was done" and carries on; test added and mutation-checked). Restarting mid-task is a test-session situation, but the same thing would happen if the app were closed and reopened while waiting.

**Verdict: the ideal demo did not pass.** A clean second attempt is needed.

### 3b. The ideal demo: attempt 2 — ❌ FAILED (AI service outage; no document created)

Task `task_c7857a5245fb`, 19 actions, 21 AI calls, about 8 minutes, no help needed from you up to the failure.
- ✅ Research was genuine and tracked: read in full EnTech Online, Quantum Zeitgeist, Physics LibreTexts (OpenStax College Physics ch. 29) and wikiHow; QuantumExplainer seen on screen. The agent counted correctly ("I have read 3 sources… I now have 4… I need one more"), so the page-count fix worked.
- ❌ Then **FreeLLMAPI returned HTTP 502 twice** ("All 1 routed attempt(s) failed with upstream provider errors", Google Gemini). lunitiAI's single retry was used up and **the whole task failed**, throwing away 8 minutes of research.
- **lunitiAI weakness, fixed:** a temporarily busy AI service now gets 3 more tries with growing waits (5 s, 15 s, 30 s), shown in the timeline; if it's still down, the task **pauses with a "Try again" button** instead of failing, keeping everything done so far. *2 tests added.*

**Verdict: did not pass.** The research half worked unassisted this time; the document half was never reached.

### 3c. The ideal demo: attempt 3: ✅ document requirements met, ⚠ with help (finished 28 November)

Task `task_4319f268d4c4`. Ran over two sessions (paused overnight after free-tier rate limits, resumed with **Try again**).
Doc: private, in your Google Drive (ID kept out of the repository), created 28 Nov 09:20 UTC.

| Requirement | Result | Evidence |
|---|---|---|
| Clear execution plan, nothing before approval | ✅ | Plan approved by you before anything ran |
| Genuinely research five sources in the browser | ✅ | Read in full by lunitiAI (from its own step log): QuantumExplainer, Space.com, SpinQ, Live Science, OpenStax College Physics ch. 29. Caltech, Britannica Kids, Argonne and a Phys.org article were opened but not used (security checks or back-tracked) |
| Read and compare rather than generate from memory | ⚠ needed a nudge | Per-source notes with URLs. The **first draft had no comparison section and no bold/italic**; you said No with a note. The second draft has a "How the Five Sources Compare" section (audience, depth, strengths for each source) |
| Sign in yourself | ✅ | Already signed in from an earlier run; lunitiAI never saw a password |
| Ask before creating the doc | ✅ | Paused twice with the full text and the source line "5 links, 5 of them opened by lunitiAI" |
| Real headings | ✅ | Read independently through the Google Docs connector: title is **Heading 1**; Core Concepts, How the Five Sources Compare, Real-World Applications, References are **Heading 2** |
| Paragraphs and bullet lists | ✅ | Real bullet lists; the comparison's sub-points are real **nested bullets (level 2)** under each source |
| Markdown bold/italic → real formatting | ✅ | Key terms are real **bold**, source titles real *italic*; no `**` or `*` left in the text |
| Genuine, clickable source links | ✅ | 5 real links in References (each title is a link, italic, underlined), all pages lunitiAI read |
| Verify the saved doc | ✅ | lunitiAI's own check on the saved export: 43/43 blocks, 5/5 headings, 5/5 links, 0 leftover marks, `verified: true`. My independent connector read agrees |
| No duplicate documents | ✅ | This task created exactly one doc (Drive search). The other doc with the same title in your Drive is from yesterday's separate test 6b |
| Unassisted | ❌ | See below |

**Help and fixes needed during this run:**
1. **Free AI limits.** Run paused overnight (HTTP 429), resumed next morning with Try again: the pause-instead-of-fail fix worked live.
2. **A single AI request hung for about an hour** (the time limit only checked the gap between data chunks). It eventually answered by itself, but the task looked frozen. **Fixed:** a hard limit for the whole answer (90 s + grace), then it pauses with Try again. *Test added.*
3. **Restarting lunitiAI used to stop a running task.** **Fixed:** an approved running task now pauses with "lunitiAI was closed… press Try again", so nothing is lost and nothing runs by itself. *Test added.*
4. **First draft missed the comparison and had no bold/italic.** You said No with a note; the second draft met both. **Fixed afterwards:** see section 4, item 16.
5. **Nested bullets would have been flattened** in the doc. Found by checking the second draft before approval, **fixed before you approved**. *Test added.* Confirmed live: level-2 bullets in the saved doc.

**Content quality (an AI matter, not an app bug):** accurate overall for beginners; a few lines oversimplify: quantum computers "exponentially faster" (only for some problems), "measuring one instantly dictates the other" (entanglement correlations can't send signals), and atomic clocks/GPS listed under "Medical Imaging".

### 3d. The ideal demo: clean repeat (attempt 4): ✅ PASSED, two qualifications

Task `task_8241262699ad`, started fresh with the exact request, 28 Nov 09:36–10:16 UTC. 30 actions, 54 AI requests (32 answered; the rest were free-tier "busy" replies that lunitiAI waited out). Doc: private, in your Google Drive (ID kept out of the repository).

**What you did:** approved the plan, pressed **Try again** once, approved the doc. No "No", no notes, no answers to questions.

| Requirement | Result | Evidence |
|---|---|---|
| Clear plan, nothing before approval | ✅ | 5-step plan; started only after you approved |
| Genuinely research five sources | ✅ | Read in full: Wikipedia (Introduction to quantum mechanics), Live Science, Britannica, QuantumExplainer, NASA Science, OpenStax (6). A Khan Academy link wouldn't click, so it moved on. It pressed **Deny** on a cookie banner by itself |
| Read and compare | ✅ | First draft already had "Comparison of Beginner-Friendly Resources"; the new draft check found nothing to send back. ⚠ The comparison mostly describes each source in turn; attempt 3's version (audience / depth / strengths) was stronger |
| Ask before creating the doc | ✅ | Paused with full text and "5 links, 5 of them opened by lunitiAI" |
| Real headings | ✅ | Connector read: Heading 1 title; Overview, Core Concepts, Comparison, References as Heading 2 |
| Paragraphs, bullet and numbered lists | ✅ | Real bullets; the comparison is a **real numbered list 1–5** (confirmed in Drive's plain-text export) |
| Markdown bold → real bold | ✅ | 10 bold labels, no `**` left. Italic: none used in this draft (proven live in attempt 3) |
| Genuine, clickable links | ✅ | 5 real links in References, all pages lunitiAI read |
| Verify the saved doc | ✅ | lunitiAI's check: 22/22 blocks, 5/5 headings, 5/5 links, 0 leftover marks, verified. My connector read agrees |
| No duplicates | ✅ | Drive: exactly one doc created by this run |

**Qualifications (judge for yourself):**
1. **One Try again** because every free AI route was rate-limited (HTTP 429). lunitiAI paused correctly and kept everything; this is a FreeLLMAPI capacity limit, not lunitiAI or your judgment.
2. **One code fix during the run, before the doc was written:** the draft used a numbered list ("1. …"), which the converter didn't support (it would have become plain paragraphs starting "1."). I fixed it and restarted the engine while the approval was waiting (the approval survived the restart). *Test added; proven live.*

Minor: the final summary says "five resources" and then lists six names (it read six, used five).

## 3e. Overall status of the ideal demo: PASSED (attempt 4), with the two qualifications above

Attempt 4 delivered every requirement with only your three approvals plus one Try again for free-tier limits: five-plus sources read in the browser, a comparison written without being asked twice, real headings, bullet and numbered lists, real bold, five genuine clickable links, the saved-content check, and one document. Italics and nested bullets were proven live in attempt 3. It isn't perfectly hands-off: a converter fix was made mid-run, and the free AI service needed one Try again. A repeat on the rebuilt .exe would remove the first qualification.

## 4. Problems found by live testing, and fixed

1. **Search redirects left a blank page.** A click or Enter started the page load a moment after lunitiAI checked for redirects. Now it waits for the load to begin and follows checked redirects. *Test added.*
2. **Search engines block hidden browsers.** In hidden ("headless") mode DuckDuckGo showed a duck-picture CAPTCHA, Brave a bot check and Bing returned no results. In a normal Edge window all worked. **Decision:** the agent's browser now opens as a normal visible Edge window by default (Settings can turn it off). Nothing is disguised: it's simply the real browser.
3. **False CAPTCHA alarm** on GeeksforGeeks (a hidden reCAPTCHA for its sign-in box). Detection now needs challenge wording, or a large visible challenge widget on a nearly empty page. *Test added.*
4. **Old tabs reused.** Tabs left open before a task confused the agent. Each task now starts with one empty tab. *Test added.*
5. **Wrong field filled** (case 3 above). The approval card now lists every field and its value before anything is sent. *Test updated.*
6. The agent opened Google Docs by hand instead of using its Docs skill. Prompt clarified.
7. **After you signed in, Continue sent it back to the sign-in page** (so it asked again). It now goes where the sign-in page was heading, but never to an address that does something by being opened (Google's `/create` link makes a blank doc), so it goes to the Docs home page instead. *Test added.*
8. **The Google Doc lost its layout and the check didn't notice (false pass).** Typing key by key into Google Docs saved every word but no paragraph breaks or headings. Now: (a) content is pasted as formatted text (real headings, paragraphs and lists; your clipboard isn't touched), with key-by-key typing only as a fallback; (b) the check reads the saved document's **structure** and only passes if each paragraph is its own paragraph and each heading a real heading. *Tests added, including the exact "everything in one paragraph" case.*
9. **It tried to create the same doc twice.** The AI now sees "DONE: this doc exists, don't create it again", and code refuses a second doc with the same title in one task. *Test added.*
10. **Raw `**bold**` asterisks in the doc, and the check didn't notice.** `**bold**` and `*italic*` are now converted to real bold and italic, and the check fails if formatting marks (`**`, `__`, `#`) appear as text. *Test added, using the exact text from the real doc.* **Proven live** in demo attempt 3.
11. **Pages that cut off a read.** Reading sometimes returned a promo box instead of the article; now reads the biggest text block. *Test added.*
12. **A busy AI service failed the whole task.** Now retries with waits, honours the reset time it's given, and pauses with Try again. *Tests added.*
13. **An AI request could hang forever.** Hard time limit for the whole answer. *Test added.*
14. **Closing lunitiAI mid-task lost the task.** Approved work now pauses with Try again instead. *Test added.*
15. **Nested bullets were flattened in Google Docs.** Sub-bullets now stay nested. *Test added; proven live.*
16. **A draft that ignored part of the task reached you.** Before showing you a Google Doc for approval, code now checks the draft against the task: if the task says "compare" there must be a comparison section; if it names a number of sources ("five resources"), lunitiAI must have read that many in full and link them; links to pages it never opened are refused. A draft that fails goes back to the AI with the reason, so you only see drafts that fit the task. *2 tests added (one through the real loop), mutation-checked.* Re-run on the two real drafts from attempt 3: the first (no comparison) would have been sent back automatically; the second passes. **Proven live in attempt 4:** the first draft fit the task and went straight to you.
17. **Numbered lists became plain paragraphs.** "1. …" lines are now real numbered lists in Google Docs (also with sub-items). *Test added; proven live in attempt 4.*

## 5. Not yet verified, and known limits

- **The draft check (section 4, item 16)** checks that a comparison section exists, not how good the comparison is.
- **Free AI limits:** long research tasks can hit FreeLLMAPI's free-tier limits and need a Try again. More provider keys in FreeLLMAPI make this rarer.
- **A clean, unassisted repeat** of the ideal demo on the rebuilt app hasn't been done yet (see 3e).
- **The packaged .exe was rebuilt** on 28 November (`release\lunitiAI-windows.zip`, 83 MB) and smoke-tested with a scratch data folder: it starts, finds the AI key, serves the new interface (identical to the tested build), and its Edge opens a real web page with a live picture. All demo runs above used the development version (`http://127.0.0.1:8120`); a full agent task hasn't been run in the .exe yet.
- **Search engines may still show "are you a robot?" checks.** lunitiAI pauses and lets you solve them yourself; it never tries to get around them.
- **The AI can make judgment mistakes** (e.g. the wrong field). That's why important actions show you exactly what will happen first.
- Free AI models vary in speed and quality; a task can take 1–3 minutes.
- One task uses the browser at a time. The agent works in websites only, not your files or other apps.
- Your Google sign-in is remembered in lunitiAI's own browser profile (`data/agent-browser`). Sign out there, or delete that folder, to remove it.

## 6. Privacy

Screenshots and the browser profile stay on this computer under `data/` (ignored by git, never uploaded). No screenshots were published. The API key stays in Windows Credential Manager / `.env` and is never sent to the browser or logged.
