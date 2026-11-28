"""The agent's own browser: Microsoft Edge driven by Playwright, with a private, persistent profile.

* Its own profile (data/agent-browser): never your normal browser's bookmarks, logins or cookies. Sign-ins you
  make in it (see open_signin_window) are remembered for later tasks.
* Every page load and every redirect hop is checked BEFORE the browser contacts the address: only normal public
  web addresses; never file://, browser-internal pages, or your own computer / local network (unless "allow
  local test sites" is switched on). Downloads, permission prompts and dialogs are refused.
* The AI sees a page as a numbered list of things it can interact with, plus the page's text.
"""
import asyncio
import ipaddress
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlparse

from playwright.async_api import Error as PWError, TimeoutError as PWTimeout, async_playwright

from . import config, db

HEADLESS_OVERRIDE: bool | None = None       # tests force headless
ALLOW_LOCAL_OVERRIDE: bool | None = None    # tests allow the local test website
MAX_TABS = 6
VIEWPORT = {"width": 1280, "height": 800}
EDGE_PATHS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


class BrowserError(Exception):
    pass


def profile_dir() -> Path:
    return config.db_path().parent / "agent-browser"


def shots_dir() -> Path:
    d = config.db_path().parent / "screenshots"     # the same folder the app already serves screenshots from
    d.mkdir(parents=True, exist_ok=True)
    return d


def show_window() -> bool:
    if HEADLESS_OVERRIDE is not None:
        return not HEADLESS_OVERRIDE
    return db.get_setting("agent_show_window", "1") == "1"     # on by default: search engines block hidden browsers


def allow_local() -> bool:
    if ALLOW_LOCAL_OVERRIDE is not None:
        return ALLOW_LOCAL_OVERRIDE
    return db.get_setting("agent_allow_local", "0") == "1"


def _host(url: str) -> str:
    return urlparse(url).hostname or url


def blocked_reason(url: str) -> str | None:
    """Why lunitiAI's browser may not open this address (None = allowed)."""
    p = urlparse(url)
    if p.scheme in ("about",) and url.startswith("about:blank"):
        return None
    if p.scheme not in ("http", "https") or not p.hostname:
        return "lunitiAI's browser only opens normal web addresses (http or https)."
    host = p.hostname.lower()
    local = host == "localhost" or host.endswith(".localhost") or host.endswith(".local")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        local = local or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified
    except ValueError:
        pass
    if local and not allow_local():
        return (f"{host} is on your own computer or local network. lunitiAI's browser doesn't open those "
                "unless you switch on “Allow local test sites” in Settings.")
    return None


SNAPSHOT_JS = r"""
() => {
  document.querySelectorAll('[data-lid]').forEach(e => e.removeAttribute('data-lid'));
  const sel = 'a[href], button, input:not([type=hidden]), textarea, select, summary, [role=button], [role=link], [role=tab],'
    + '[role=menuitem], [role=checkbox], [role=textbox], [role=searchbox], [role=combobox], [contenteditable=""], [contenteditable=true]';
  const vh = innerHeight, out = [];
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom < -vh || r.top > vh * 2.5) continue;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || st.opacity === '0') continue;
    const tag = el.tagName.toLowerCase(), type = (el.getAttribute('type') || '').toLowerCase();
    const name = (el.getAttribute('aria-label') || el.innerText || (type !== 'password' ? el.value : '') || el.placeholder
      || el.title || el.alt || el.getAttribute('name') || '').trim().replace(/\s+/g, ' ').slice(0, 90);
    if (!name && !['input', 'textarea', 'select'].includes(tag)) continue;
    n++; el.setAttribute('data-lid', String(n));
    out.push({ id: n, tag, type, role: el.getAttribute('role') || '', name,
      href: tag === 'a' ? (el.href || '').slice(0, 140) : '',
      value: (tag === 'input' || tag === 'textarea') && type !== 'password' ? (el.value || '').slice(0, 60) : '',
      placeholder: (el.placeholder || '').slice(0, 60), inView: r.top < vh && r.bottom > 0 });
    if (n >= 90) break;
  }
  // the page's main text: the BIGGEST article/main block (the first one is often a promo or newsletter box)
  const main = (() => { let best = document.body, n = 0; for (const e of document.querySelectorAll('article, main, [role=main]')) { const l = (e.innerText || '').length; if (l > n) { n = l; best = e; } } return n >= 600 ? best : document.body; })();
  const text = ((main && main.innerText) || '').replace(/\n{3,}/g, '\n\n').slice(0, 3500);
  const pw = [...document.querySelectorAll('input[type=password]')].some(e => e.getBoundingClientRect().width > 0);
  // A real "are you a person?" page: the wording of a challenge, or a big visible challenge widget on a page with
  // little else on it. (Many normal pages carry a small hidden reCAPTCHA for their sign-in box: that isn't a challenge.)
  const bodyText = (document.body && document.body.innerText) || '';
  const phrase = /unusual traffic|verify (that )?you are (a )?human|are you a robot|bots use DuckDuckGo too|complete the following challenge|verifying you('|’)re not a bot|checking your browser before/i.test(bodyText.slice(0, 4000));
  const widgets = [...document.querySelectorAll('iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="challenges.cloudflare"], iframe[src*="turnstile"]')]
    .filter(f => { const r = f.getBoundingClientRect(); return r.width > 250 && r.height > 60 && r.top < innerHeight && r.bottom > 0; });
  const captcha = phrase || (widgets.length > 0 && bodyText.trim().length < 2000);
  return { elements: out, text, scrollY: Math.round(scrollY), height: document.body ? document.body.scrollHeight : 0, vh, password: pw, captcha };
}
"""

ELEMENT_INFO_JS = r"""
(el) => {
  const t = (el.getAttribute('type') || '').toLowerCase(), tag = el.tagName.toLowerCase();
  const hints = [el.name, el.id, el.getAttribute('autocomplete'), el.getAttribute('aria-label'), el.placeholder, el.getAttribute('role')].join(' ').toLowerCase();
  const form = el.closest('form');
  const text = (el.getAttribute('aria-label') || el.innerText || el.value || el.title || '').trim().replace(/\s+/g, ' ').slice(0, 120);
  return { tag, type: t, text, hints, inForm: !!form,
    isSearch: t === 'search' || el.getAttribute('role') === 'searchbox' || /search|\bq\b|query/.test(hints) || (form && /search/.test((form.getAttribute('role') || '') + ' ' + (form.action || ''))),
    isSubmit: (tag === 'button' && (t === 'submit' || (t === '' && !!form))) || (tag === 'input' && (t === 'submit' || t === 'image')) };
}
"""


FORM_VALUES_JS = r"""
(el) => {
  const form = el.closest('form');
  if (!form) return [];
  const out = [];
  for (const f of form.querySelectorAll('input, textarea, select')) {
    const t = (f.getAttribute('type') || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset'].includes(t)) continue;
    const lab = (f.id && form.querySelector('label[for="' + CSS.escape(f.id) + '"]')) || f.closest('label');
    const name = ((lab && lab.innerText) || f.getAttribute('aria-label') || f.placeholder || f.name || 'Field').trim().replace(/\s+/g, ' ').slice(0, 60);
    let value;
    if (t === 'password') value = f.value ? '(hidden)' : '';
    else if (t === 'checkbox' || t === 'radio') { if (!f.checked) continue; value = 'ticked'; }
    else if (f.tagName === 'SELECT') value = f.selectedOptions[0] ? f.selectedOptions[0].text : '';
    else value = f.value;
    out.push({ name, value: (value || '').slice(0, 500) });
  }
  return out;
}
"""


MAIN_TEXT_JS = """(() => { let best = document.body, n = 0; for (const e of document.querySelectorAll('article, main, [role=main]')) { const l = (e.innerText || '').length; if (l > n) { n = l; best = e; } } return n >= 600 ? best : document.body; })()"""


class Session:
    """One persistent Edge session shared by agent tasks (one task at a time)."""

    def __init__(self):
        self.pw = None
        self.ctx = None
        self.page = None
        self.blocked: list[str] = []
        self.redirect: str | None = None
        self.signin_proc: subprocess.Popen | None = None
        self._shot: tuple[float, bytes] = (0.0, b"")
        self._lock: asyncio.Lock | None = None

    # ---------------------------------------------------------- lifecycle
    @property
    def running(self) -> bool:
        return self.ctx is not None

    async def ensure(self) -> None:
        if self.ctx:
            return
        if self.signin_window_open():
            raise BrowserError("The sign-in window is still open. Close it when you've finished signing in, then press Continue.")
        self.pw = await async_playwright().start()
        try:
            self.ctx = await self.pw.chromium.launch_persistent_context(
                str(profile_dir()), channel="msedge", headless=not show_window(), viewport=VIEWPORT,
                accept_downloads=False, permissions=[], service_workers="block",
                args=["--no-first-run", "--no-default-browser-check"])
        except PWError as e:
            await self.pw.stop()
            self.pw = None
            raise BrowserError("lunitiAI couldn't open Microsoft Edge. Make sure Edge is installed and that the "
                               "sign-in window is closed, then try again.") from e
        await self.ctx.route("**/*", self._guard)
        self.page = self.ctx.pages[0] if self.ctx.pages else await self.ctx.new_page()
        self._prepare(self.page)
        self.ctx.on("page", self._on_new_page)

    async def fresh_start(self) -> None:
        """A new task starts with one empty tab, not whatever was left open before."""
        await self.ensure()
        for p in self.ctx.pages[1:]:
            try:
                await p.close()
            except PWError:
                pass
        self.page = self.ctx.pages[0] if self.ctx.pages else await self.ctx.new_page()
        self.redirect = None
        self.blocked.clear()
        try:
            await self.page.goto("about:blank")
        except PWError:
            pass

    async def close(self) -> None:
        if self.ctx:
            try:
                await self.ctx.close()
            except PWError:
                pass
        if self.pw:
            await self.pw.stop()
        self.pw = self.ctx = self.page = None

    def _prepare(self, page) -> None:
        page.on("dialog", lambda d: asyncio.ensure_future(d.dismiss()))
        page.set_default_timeout(20_000)

    def _on_new_page(self, page) -> None:
        if len(self.ctx.pages) > MAX_TABS:
            asyncio.ensure_future(page.close())
            return
        self._prepare(page)
        self.page = page                       # a link that opened a new tab: work in that tab

    # ---------------------------------------------------------- the safety checkpoint for every page load
    async def _guard(self, route):
        req = route.request
        url = req.url
        if not req.is_navigation_request():
            if url.startswith(("data:", "blob:")):
                return await route.continue_()
            if blocked_reason(url):
                return await route.abort("blockedbyclient")
            return await route.continue_()
        try:
            is_main = req.frame.parent_frame is None
        except PWError:
            is_main = False
        if blocked_reason(url):
            if is_main:
                self.blocked.append(url)
            return await route.abort("blockedbyclient")
        try:
            resp = await route.fetch(max_redirects=0)
        except PWError:
            return await route.abort("failed")
        hops = 0
        while 300 <= resp.status < 400 and resp.headers.get("location"):
            target = urljoin(resp.url or url, resp.headers["location"])
            if blocked_reason(target):
                if is_main:
                    self.blocked.append(target)
                return await route.abort("blockedbyclient")
            if is_main:                        # the page itself: lunitiAI opens the next hop as a fresh, checked load
                self.redirect = target
                return await route.fulfill(status=200, content_type="text/html", body="<html><body></body></html>")
            hops += 1
            if hops > 10:
                return await route.abort("failed")
            try:
                resp = await route.fetch(url=target, method="GET", max_redirects=0)
            except PWError:
                return await route.abort("failed")
        return await route.fulfill(response=resp)

    async def _settle(self) -> None:
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=15_000)
            await self.page.wait_for_load_state("networkidle", timeout=4_000)
        except PWTimeout:
            pass

    async def _follow_redirects(self) -> None:
        if self.blocked:
            target = self.blocked[0]
            self.blocked.clear()
            raise BrowserError(f"The page tried to send lunitiAI to {_host(target)}, which isn't allowed, so it stopped there.")
        if self.redirect:
            await self.goto(self.redirect)

    async def _after_input(self) -> None:
        """A click or Enter may start a page load a moment later: give it time to begin, wait for it, and open any
        redirect it led to as a fresh, checked page load."""
        await asyncio.sleep(0.4)
        await self._settle()
        for _ in range(3):
            if not (self.redirect or self.blocked):
                break
            await self._follow_redirects()
            await asyncio.sleep(0.2)

    # ---------------------------------------------------------- actions
    async def goto(self, url: str) -> None:
        await self.ensure()
        target = url
        for _ in range(11):
            reason = blocked_reason(target)
            if reason:
                raise BrowserError(reason)
            self.redirect = None
            self.blocked.clear()
            try:
                await self.page.goto(target, wait_until="domcontentloaded", timeout=30_000)
            except PWTimeout:
                raise BrowserError(f"{_host(target)} took too long to load.")
            except PWError:
                if self.blocked:
                    raise BrowserError(f"The page tried to send lunitiAI to {_host(self.blocked[0])}, which isn't allowed, so it stopped there.")
                raise BrowserError(f"lunitiAI couldn't open {target}. Check the address and your internet connection.")
            if self.blocked:
                raise BrowserError(f"The page tried to send lunitiAI to {_host(self.blocked[0])}, which isn't allowed, so it stopped there.")
            if not self.redirect:
                await self._settle()
                return
            target = self.redirect
        raise BrowserError(f"{_host(url)} kept redirecting, so lunitiAI gave up.")

    async def search(self, query: str) -> str:
        url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query)
        await self.goto(url)
        return url

    def _element(self, eid: int):
        if not self.page:
            raise BrowserError("The browser was closed since then, so that page isn't open any more.")
        return self.page.locator(f'[data-lid="{int(eid)}"]').first

    async def element_info(self, eid: int) -> dict:
        loc = self._element(eid)
        if await loc.count() == 0:
            raise BrowserError(f"Element {eid} isn't on the page any more (the page may have changed). Look again.")
        return await loc.evaluate(ELEMENT_INFO_JS)

    async def form_values(self, eid: int) -> list[dict]:
        """What the form around this element would send: each field's label and current value."""
        try:
            return await self._element(eid).evaluate(FORM_VALUES_JS)
        except PWError:
            return []

    async def focused_info(self) -> dict | None:
        try:
            return await self.page.evaluate("() => { const el = document.activeElement; return el && el !== document.body ? (" +
                                            ELEMENT_INFO_JS + ")(el) : null }")
        except PWError:
            return None

    async def click(self, eid: int) -> None:
        loc = self._element(eid)
        if await loc.count() == 0:
            raise BrowserError(f"Element {eid} isn't on the page any more. Look again.")
        self.redirect = None
        self.blocked.clear()
        try:
            await loc.scroll_into_view_if_needed(timeout=5_000)
            await loc.click(timeout=8_000)
        except PWTimeout:
            raise BrowserError(f"Element {eid} couldn't be clicked (it may be covered or disabled).")
        await self._after_input()

    async def type(self, eid: int, text: str, submit: bool = False) -> None:
        loc = self._element(eid)
        if await loc.count() == 0:
            raise BrowserError(f"Element {eid} isn't on the page any more. Look again.")
        info = await loc.evaluate(ELEMENT_INFO_JS)
        try:
            if info["tag"] in ("input", "textarea"):
                await loc.fill(text, timeout=8_000)
            else:
                await loc.click(timeout=8_000)
                await self.page.keyboard.insert_text(text)
        except PWTimeout:
            raise BrowserError(f"Element {eid} didn't accept typing.")
        if submit:
            self.redirect = None
            self.blocked.clear()
            await self.page.keyboard.press("Enter")
            await self._after_input()

    async def press(self, key: str) -> None:
        self.redirect = None
        self.blocked.clear()
        await self.page.keyboard.press(key)
        await self._after_input()

    async def scroll(self, direction: str) -> None:
        await self.page.mouse.wheel(0, 650 if direction != "up" else -650)
        await asyncio.sleep(0.4)

    async def back(self) -> None:
        self.redirect = None
        await self.page.go_back(wait_until="domcontentloaded")
        await self._settle()

    async def forward(self) -> None:
        await self.page.go_forward(wait_until="domcontentloaded")
        await self._settle()

    async def reload(self) -> None:
        await self.page.reload(wait_until="domcontentloaded")
        await self._settle()

    async def switch_tab(self, index: int) -> None:
        pages = self.ctx.pages
        if not 0 <= index < len(pages):
            raise BrowserError(f"There is no tab {index}.")
        self.page = pages[index]
        await self.page.bring_to_front()

    async def read(self, eid: int | None = None, limit: int = 8_000) -> str:
        if eid:
            loc = self._element(eid)
            if await loc.count() == 0:
                raise BrowserError(f"Element {eid} isn't on the page any more.")
            text = await loc.inner_text()
        else:
            text = await self.page.evaluate("() => " + MAIN_TEXT_JS + ".innerText")
        text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t\u00a0]+", " ", text or "")).strip()
        return text[:limit]

    # ---------------------------------------------------------- what the agent and the person see
    async def snapshot(self) -> dict:
        await self.ensure()
        if self.redirect or self.blocked:          # a page load the page started by itself, finished since
            await self._follow_redirects()
        try:
            data = await self.page.evaluate(SNAPSHOT_JS)
        except PWError:
            data = {"elements": [], "text": "", "scrollY": 0, "height": 0, "vh": 0, "password": False, "captcha": False}
        data.update(await self.state())
        return data

    async def state(self) -> dict:
        if not self.ctx:
            return {"open": False, "tabs": [], "url": "", "title": "", "loading": False}
        tabs = []
        for i, p in enumerate(self.ctx.pages):
            try:
                title = await p.title()
            except PWError:
                title = ""
            tabs.append({"index": i, "title": title or p.url, "url": p.url, "active": p is self.page})
        try:
            loading = await self.page.evaluate("document.readyState") != "complete"
        except PWError:
            loading = True
        return {"open": True, "tabs": tabs, "url": self.page.url, "title": next((t["title"] for t in tabs if t["active"]), ""),
                "loading": loading}

    async def live_screenshot(self) -> bytes:
        """A fresh JPEG of the current tab, at most every 0.6 s (the in-app live view polls this)."""
        if not self.page:
            return b""
        now = time.monotonic()
        if now - self._shot[0] < 0.6 and self._shot[1]:
            return self._shot[1]
        try:
            img = await self.page.screenshot(type="jpeg", quality=70, timeout=4_000)
            self._shot = (now, img)
        except PWError:
            pass
        return self._shot[1]

    async def evidence_screenshot(self, name: str) -> str | None:
        if not self.page:
            return None
        try:
            await self.page.screenshot(path=str(shots_dir() / name), type="jpeg", quality=72, timeout=6_000)
            return name
        except PWError:
            return None

    # ---------------------------------------------------------- signing in: the person does it themselves
    def signin_window_open(self) -> bool:
        return self.signin_proc is not None and self.signin_proc.poll() is None

    async def open_signin_window(self, url: str) -> None:
        """Close the automated browser and open a NORMAL Edge window on the agent's own profile, so the person signs
        in themselves (lunitiAI never sees the password, and the site sees an ordinary browser)."""
        edge = next((p for p in EDGE_PATHS if Path(p).exists()), None)
        if not edge:
            raise BrowserError("Microsoft Edge wasn't found, so the sign-in window can't open.")
        if blocked_reason(url):
            url = "about:blank"
        await self.close()
        profile_dir().mkdir(parents=True, exist_ok=True)
        self.signin_proc = subprocess.Popen([edge, f"--user-data-dir={profile_dir()}", "--no-first-run",
                                             "--no-default-browser-check", "--new-window", url])


_session: Session | None = None


def session() -> Session:
    global _session
    if _session is None:
        _session = Session()
    return _session


async def reset_session() -> None:
    global _session
    if _session:
        await _session.close()
    _session = None
