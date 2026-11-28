"""The browser agent, end to end: a scripted fake AI drives real (headless) Microsoft Edge against a local test site.

The fake AI only chooses actions. Everything else is real: the browser, the safety rules, approvals, pauses, the
evidence screenshots, and what the test website actually receives.
"""
import json
import time

import pytest

from test_web import EDGE, FORM, LocalTestSite

pytestmark = pytest.mark.skipif(not EDGE, reason="Microsoft Edge is not installed")

PLAN = json.dumps({"understanding": "Send a message through the test contact form.",
                   "steps": ["Open the contact form", "Fill it in", "Send it after you say yes", "Report back"],
                   "sites": ["127.0.0.1"], "needs_signin": [], "needs_ok": ["Sending the form"], "can_do": True})


def act(action, thought="Doing the next step", plan_step=1):
    return json.dumps({"thought": thought, "plan_step": plan_step, "action": action})


@pytest.fixture
def site(env, monkeypatch):
    from agent import browser
    monkeypatch.setattr(browser, "HEADLESS_OVERRIDE", True)
    monkeypatch.setattr(browser, "ALLOW_LOCAL_OVERRIDE", True)
    s = LocalTestSite()
    yield s
    s.server.shutdown()


def start(client, text="Send a hello message through the contact form"):
    r = client.post("/api/agent/tasks", json={"instruction": text})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def wait(client, tid, until=("awaiting_approval", "waiting_for_you", "completed", "failed", "stopped"), timeout=60):
    deadline = time.time() + timeout
    while True:
        t = client.get(f"/api/agent/tasks/{tid}").json()
        if t["status"] in until:
            return t
        if time.time() > deadline:
            raise AssertionError(f"task still {t['status']}: {[s['title'] for s in t['steps']]}")
        time.sleep(0.05)


def titles(t):
    return [s["title"] for s in t["steps"]]


# ---------------------------------------------------------------------------------------------------------------
def test_full_task_sends_form_only_after_your_ok(client, site, fake_ai):
    fake_ai.script = [PLAN,
                      act({"type": "goto", "url": f"{site.base}/contact"}),
                      act({"type": "type", "id": 1, "text": "Ada"}, plan_step=2),
                      act({"type": "type", "id": 3, "text": "Hello from lunitiAI"}, plan_step=2),
                      act({"type": "click", "id": 5}, plan_step=3),
                      act({"type": "read"}, plan_step=4),
                      act({"type": "finish", "summary": "Sent the message; the site said thanks.",
                           "evidence": [f"{site.base}/submit"]}, plan_step=4)]
    tid = start(client)
    t = wait(client, tid)
    assert t["status"] == "awaiting_approval" and t["pending"]["kind"] == "plan"
    assert t["plan"][0] == "Open the contact form" and site.hosts_seen == []        # nothing happens before your OK

    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["status"] == "waiting_for_you" and t["pending"]["kind"] == "action"
    assert "Send message" in t["pending"]["title"] and site.posts == []              # paused BEFORE sending
    assert t["pending"]["screenshot"]
    preview = t["pending"]["preview"]                                                 # exactly what would be sent
    assert "Your name: Ada" in preview and "Message: Hello from lunitiAI" in preview and "Email: (empty)" in preview

    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    assert t["status"] == "completed", titles(t)
    assert site.posts == [{"name": "Ada", "email": "", "msg": "Hello from lunitiAI", "cardnumber": ""}]
    assert t["report"]["summary"].startswith("Sent the message")
    assert t["report"]["final_url"].endswith("/submit")
    read = next(s for s in t["steps"] if (s["action"] or {}).get("type") == "read")
    assert "We got your message" in read["detail"]                                   # the agent really read the page
    shots = [s["screenshot"] for s in t["steps"] if s["screenshot"]]
    assert shots and client.get(f"/api/screenshots/{shots[0]}").status_code == 200
    assert t["ai_calls"] == 7
    assert client.get("/api/agent/tasks").json()[0]["id"] == tid


def test_saying_no_means_nothing_is_sent(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/contact"}), act({"type": "click", "id": 5}),
                      act({"type": "finish", "summary": "You didn't want it sent, so I stopped.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["pending"]["kind"] == "action"
    client.post(f"/api/agent/tasks/{tid}/decline", json={"note": "not today"})
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    assert t["status"] == "completed" and site.posts == []
    assert any(x.startswith("You said no") for x in titles(t))
    assert "not today" in fake_ai.requests[-1]["messages"][-1]["content"]           # the AI was told


def test_never_types_into_password_or_payment_fields(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/contact"}),
                      act({"type": "type", "id": 4, "text": "4111 1111 1111 1111"}),     # card number field
                      act({"type": "finish", "summary": "Couldn't do it.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    failed = [s for s in t["steps"] if s["ok"] == 0 and s["kind"] == "action"]
    assert failed and "never types into password, payment" in failed[0]["detail"]
    assert site.posts == []


def test_password_box_pauses_for_you_to_sign_in(client, site, fake_ai):
    site_login = f"{site.base}/form"            # the form has a visible password box
    fake_ai.script = [PLAN, act({"type": "goto", "url": site_login})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["status"] == "waiting_for_you" and t["pending"]["kind"] == "signin"
    assert t["pending"]["site"] == "127.0.0.1"
    from agent.agent import SITE_NAMES
    assert SITE_NAMES["accounts.google.com"] == "Google"
    assert client.post(f"/api/agent/tasks/{tid}/approve").status_code == 409          # not a yes/no question
    t = client.post(f"/api/agent/tasks/{tid}/stop").json()
    assert t["status"] == "stopped"


def test_local_network_blocked_unless_allowed(client, site, fake_ai, monkeypatch):
    from agent import browser
    monkeypatch.setattr(browser, "ALLOW_LOCAL_OVERRIDE", False)
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/news"}),
                      act({"type": "goto", "url": "file:///C:/Windows/win.ini"}),
                      act({"type": "finish", "summary": "Blocked.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    errors = [s["detail"] for s in t["steps"] if s["ok"] == 0]
    assert "own computer or local network" in errors[0] and "only opens normal web addresses" in errors[1]
    assert site.hosts_seen == []                                                     # never contacted


def test_refuses_tasks_it_should_not_do(client, site, fake_ai):
    fake_ai.script = [json.dumps({"understanding": "Buy things.", "steps": [], "can_do": False,
                                  "reason": "lunitiAI doesn't make purchases."})]
    t = wait(client, start(client, "Buy me a new laptop with my saved card"))
    assert t["status"] == "failed" and t["report"]["summary"] == "lunitiAI doesn't make purchases."
    assert client.post(f"/api/agent/tasks/{t['id']}/approve").status_code == 409


def test_change_the_plan_before_approving(client, site, fake_ai):
    fake_ai.script = [PLAN, PLAN.replace("Report back", "Report back in one line")]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/decline", json={"note": "Keep the report to one line"})
    t = wait(client, tid)
    assert t["status"] == "awaiting_approval" and t["plan"][-1] == "Report back in one line"
    assert "Keep the report to one line" in fake_ai.requests[-1]["messages"][-1]["content"]


def test_stop_while_the_ai_is_thinking(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/news"})]
    tid = start(client)
    wait(client, tid)
    fake_ai.delay = 3
    client.post(f"/api/agent/tasks/{tid}/approve")
    time.sleep(0.5)
    t = client.post(f"/api/agent/tasks/{tid}/stop").json()
    assert t["status"] == "stopped"
    time.sleep(3)
    assert site.hosts_seen == []                                                     # the next action never ran


def test_unreadable_ai_answers_fail_honestly(client, site, fake_ai):
    fake_ai.script = [PLAN, "I think I will click something", "still not json"]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    assert t["status"] == "failed" and "couldn't be understood" in t["report"]["summary"]


def test_enter_in_a_form_needs_your_ok(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/contact"}),
                      act({"type": "type", "id": 1, "text": "Ada", "submit": True})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["pending"]["kind"] == "action" and "press Enter" in t["pending"]["title"]
    assert site.posts == []


def test_live_view_and_manual_browsing(client, site, fake_ai):
    r = client.post("/api/browser/open", json={"url": f"{site.base}/news"})
    assert r.status_code == 200 and r.json()["url"].endswith("/news")
    img = client.get("/api/browser/live")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg" and len(img.content) > 1000
    assert client.post("/api/browser/open", json={"url": "chrome://settings"}).status_code == 409


def test_search_that_redirects_lands_on_the_result(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/find"}),
                      act({"type": "type", "id": 1, "text": "widget price", "submit": True}),
                      act({"type": "read"}), act({"type": "finish", "summary": "It costs 10 EUR.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    typed = next(s for s in t["steps"] if (s["action"] or {}).get("type") == "type")
    assert typed["ok"] == 1 and typed["url"].endswith("/news")          # followed the redirect straight away
    read = next(s for s in t["steps"] if (s["action"] or {}).get("type") == "read")
    assert "Widget: 10 EUR" in read["detail"]


def test_real_challenges_pause_but_hidden_widgets_dont(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/article"}), act({"type": "read"}),
                      act({"type": "goto", "url": f"{site.base}/challenge"})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["status"] == "waiting_for_you" and t["pending"]["kind"] == "captcha"
    assert t["pending"]["url"].endswith("/challenge")                              # not the article page
    assert any((s["action"] or {}).get("type") == "read" and "Spacetime curves" in (s["detail"] or "") for s in t["steps"])


def test_each_task_starts_with_one_fresh_tab(client, site, fake_ai):
    client.post("/api/browser/open", json={"url": f"{site.base}/news"})
    fake_ai.script = [PLAN, act({"type": "finish", "summary": "Nothing to do.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    wait(client, tid, until=("completed", "failed", "stopped"))
    page = fake_ai.requests[-1]["messages"][-1]["content"]
    assert "URL: about:blank" in page and "/news" not in page


def test_after_signing_in_it_goes_where_the_sign_in_page_was_heading():
    from agent.agent import after_signin_url
    g = ("https://accounts.google.com/v3/signin/identifier?continue=https://docs.google.com/document/u/0/create"
         "&followup=https://docs.google.com/document/u/0/create&service=wise")
    assert after_signin_url(g) == "https://docs.google.com/document/u/0/"                  # not /create: that makes a doc
    assert after_signin_url("https://example.com/login?next=https://example.com/inbox") == "https://example.com/inbox"
    assert after_signin_url("https://accounts.google.com/ServiceLogin") is None          # never back to sign-in
    assert after_signin_url("https://shop.example/login?next=javascript:alert(1)") is None
    assert after_signin_url("https://forum.example/thread/5") == "https://forum.example/thread/5"


def test_never_creates_the_same_google_doc_twice(client, site, fake_ai):
    from agent import agent, db
    fake_ai.script = [PLAN, act({"type": "google_doc", "title": "My Paper", "content": "# My Paper\nSome long enough text."}),
                      act({"type": "finish", "summary": "Done.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    # pretend this task already made and checked the document
    agent._step(tid, "check", "Checked the document saved correctly", ok=True, detail=json.dumps(
        {"kind": "google_doc", "url": "https://docs.google.com/document/d/abc/edit", "title": "My Paper",
         "paragraphs_expected": 2, "paragraphs_found": 2, "verified": True}))
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped", "waiting_for_you"))
    assert t["status"] == "completed", t["pending"]                                 # no second "create" approval
    refused = [s for s in t["steps"] if s["ok"] == 0]
    assert refused and "already created" in refused[0]["detail"]
    prompt = fake_ai.requests[1]["messages"][-1]["content"]
    assert "DONE: the Google Doc" in prompt and "Do not create it again" in prompt


DOC = "\n".join(["# Quantum Basics", "## Introduction", "Quantum physics studies tiny things.", "- Superposition",
                "## Conclusion", "It is strange but useful."])


def test_doc_check_needs_real_headings_and_paragraphs():
    from agent.agent import _doc_html, _plain_lines, check_doc_structure
    lines = _plain_lines(DOC)
    good = _doc_html(lines).replace("<ul>", "<ul class='x'>")                       # what a well-formatted doc exports
    r = check_doc_structure(lines, "<html><head><style>p{}</style></head><body>" + good + "</body></html>")
    assert r["verified"] and r["paragraphs_found"] == 6 and r["headings_found"] == 3
    # the real failure we saw: every word saved, but run together in ONE paragraph with no headings
    squashed = "<p>" + "".join(t for _, t in lines) + "</p>"
    r = check_doc_structure(lines, squashed)
    assert not r["verified"] and r["paragraphs_found"] == 0 and r["headings_found"] == 0
    # right paragraphs, but headings typed as plain text: still not verified
    flat = "".join(f"<p>{t}</p>" for _, t in lines)
    r = check_doc_structure(lines, flat)
    assert r["paragraphs_found"] == 6 and r["headings_found"] == 0 and not r["verified"]


def test_bold_marks_become_real_bold_and_leftover_asterisks_fail_the_check():
    from agent.agent import _doc_html, _plain_lines, check_doc_structure
    lines = _plain_lines("# Light" + chr(10) + "- **Lasers**: use *quantum* jumps.")
    good = _doc_html(lines)
    assert "<strong>Lasers</strong>" in good and "<em>quantum</em>" in good and "**" not in good
    assert check_doc_structure(lines, good)["verified"]
    shown = "<h1>Light</h1><ul><li>**Lasers**: use *quantum* jumps.</li></ul>"   # what we saw in the real doc
    r = check_doc_structure(lines, shown)
    assert r["leftover_marks"] == 2 and not r["verified"]                         # the opening and closing **


def test_links_become_real_links_and_still_check_out():
    from agent.agent import _doc_html, _plain_lines, check_doc_structure, links_in
    nl = chr(10)
    content = nl.join(["# Guide", "## References", "- [Khan Academy: Quantum physics](https://www.khanacademy.org/science/physics/quantum-physics)",
                       "- NASA overview: https://science.nasa.gov/quantum."])
    lines = _plain_lines(content)
    html = _doc_html(lines)
    assert '<a href="https://www.khanacademy.org/science/physics/quantum-physics">Khan Academy: Quantum physics</a>' in html
    assert '<a href="https://science.nasa.gov/quantum">https://science.nasa.gov/quantum</a>.' in html   # full stop not in link
    assert links_in(content) == ["https://www.khanacademy.org/science/physics/quantum-physics", "https://science.nasa.gov/quantum"]
    assert check_doc_structure(lines, html)["verified"]
    raw = "<h1>Guide</h1><h2>References</h2><ul><li>[Khan Academy](https://www.khanacademy.org/x)</li></ul>"
    assert check_doc_structure(_plain_lines("# Guide" + nl + "## References" + nl + "- [Khan Academy](https://www.khanacademy.org/x)"),
                               raw)["leftover_marks"] >= 1                                   # link syntax shown as text


def test_every_source_link_is_checked_against_pages_really_visited(client, site, fake_ai):
    from agent import agent
    fake_ai.script = [PLAN]
    tid = start(client)
    wait(client, tid)
    agent._step(tid, "action", "Read the page", url="https://www.khanacademy.org/science/physics/quantum-physics/", ok=True,
                action={"type": "read"})
    agent._step(tid, "action", "Opened nasa", url="https://science.nasa.gov/quantum", ok=False)      # failed: doesn't count
    content = "- [Khan](https://khanacademy.org/science/physics/quantum-physics)" + chr(10) + "- https://science.nasa.gov/quantum"
    r = agent.check_sources(tid, content)
    assert r == {"links": 2, "links_visited": 1, "unvisited": ["https://science.nasa.gov/quantum"]}
    assert agent.read_pages(tid) == ["https://www.khanacademy.org/science/physics/quantum-physics/"]


def test_read_gets_the_article_not_a_promo_box(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/promo"}), act({"type": "read"}),
                      act({"type": "finish", "summary": "Read it.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    read = next(s for s in t["steps"] if (s["action"] or {}).get("type") == "read")
    assert "Two particles share one quantum state" in read["detail"]
    assert "Subscribe to our newsletter" not in read["detail"]


def test_approved_click_after_the_browser_closed_does_nothing_and_carries_on(client, site, fake_ai):
    from agent import browser
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/contact"}), act({"type": "click", "id": 5}),
                      act({"type": "finish", "summary": "The page had closed, so nothing was sent.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["pending"]["kind"] == "action"
    client.portal.call(browser.reset_session)                 # like lunitiAI being restarted while you decide
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    assert t["status"] == "completed", [s["title"] for s in t["steps"]]
    assert site.posts == []
    assert any(s["title"].startswith("Couldn't do what you approved") and s["ok"] == 0 for s in t["steps"])


def test_a_busy_ai_service_is_retried_and_the_task_carries_on(client, site, fake_ai):
    fake_ai.script = [PLAN, 502, 502, 502, 502, act({"type": "finish", "summary": "Done after the hiccup.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped", "waiting_for_you"))
    assert t["status"] == "completed"
    assert any("busy, so lunitiAI is trying again" in s["title"] for s in t["steps"])


def test_when_the_ai_service_stays_down_the_task_pauses_instead_of_failing(client, site, fake_ai):
    fake_ai.script = [PLAN, act({"type": "goto", "url": f"{site.base}/news"})] + [502] * 8 + \
                     [act({"type": "finish", "summary": "Finished later.", "evidence": []})]
    tid = start(client)
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid)
    assert t["status"] == "waiting_for_you" and t["pending"]["kind"] == "retry"      # nothing lost
    r = client.post(f"/api/agent/tasks/{tid}/answer", json={"text": "Try again"})
    assert r.status_code == 200
    t = wait(client, tid, until=("completed", "failed", "stopped"))
    assert t["status"] == "completed"
    assert any(s["title"] == "Opened 127.0.0.1" and s["ok"] == 1 for s in t["steps"])  # the earlier work is still there


def test_rate_limit_reset_time_is_understood():
    from agent.agent import reset_wait
    msg = ("FreeLLMAPI returned HTTP 429: All models exhausted: 13 routes checked (13 rate-limited or on cooldown). "
           "Add more API keys or wait for rate limits to reset. Soonest reset ~88s.")
    assert reset_wait(msg) == 88
    assert reset_wait("Soonest reset ~2s") == 2
    assert reset_wait("HTTP 502 upstream error") is None
    assert reset_wait(None) is None


def test_ai_request_that_never_finishes_times_out(env, monkeypatch):
    """Seen live: a request to the AI service stayed open for an hour and the task froze. It must give up."""
    import asyncio, time
    import httpx
    from agent import ai
    monkeypatch.setenv("LUNITI_AI_TIMEOUT_SECONDS", "0.3")

    async def never_answers(request):
        await asyncio.sleep(3600)

    ai.set_transport(httpx.MockTransport(never_answers))
    start = time.perf_counter()
    try:
        asyncio.run(ai.chat("hello", "auto:reliable"))
    except ai.AIError as e:
        assert e.error_type == "timeout"
    else:
        raise AssertionError("expected a timeout")
    assert time.perf_counter() - start < 3


def test_restart_pauses_approved_work_instead_of_throwing_it_away(client):
    """An approved task that was running when lunitiAI closed waits for Try again; nothing runs by itself."""
    from agent import agent as A, db
    with db.connect() as conn:
        conn.execute("INSERT INTO agent_tasks (id, instruction, status, created_at) VALUES ('task_run', 'x', 'running', ?)",
                     (db.now(),))
        conn.execute("INSERT INTO agent_tasks (id, instruction, status, created_at) VALUES ('task_plan', 'y', 'planning', ?)",
                     (db.now(),))
    A.recover_after_restart()
    run, plan = A.get_task("task_run"), A.get_task("task_plan")
    assert run["status"] == "waiting_for_you" and run["pending"]["kind"] == "retry"
    assert run["pending"]["reason"] == "restart"
    assert plan["status"] == "stopped"



def test_sub_bullets_stay_nested_under_their_bullet():
    """Seen live: a comparison written as bullets with indented sub-points. They must stay nested in the doc."""
    from agent.agent import _plain_lines, _doc_html
    md = ("## Compare\n\n- *Source A* (Site)\n  - **Audience**: beginners\n  - **Depth**: light\n\n"
          "- *Source B* (Other)\n  - **Audience**: students\nAfter the list.\n\n  - indented but not under a bullet")
    lines = _plain_lines(md)
    assert [k for k, _ in lines] == ["h2", "li", "li2", "li2", "li", "li2", "p", "li"]
    html = _doc_html(lines)
    assert ("<ul><li><em>Source A</em> (Site)<ul><li><strong>Audience</strong>: beginners</li>"
            "<li><strong>Depth</strong>: light</li></ul></li><li><em>Source B</em> (Other)<ul>") in html
    assert "</ul></li></ul><p>After the list.</p><ul><li>indented but not under a bullet</li></ul>" in html
    assert html.count("<ul>") == html.count("</ul>") and html.count("<li>") == html.count("</li>")



def test_doc_draft_is_checked_against_the_task_before_the_person_is_asked():
    """Seen live: asked to compare five sources, the first draft had no comparison. Code sends it back to the AI."""
    from agent.agent import draft_problems
    task = ("Research five reliable beginner-friendly resources about quantum physics. Read and compare them, "
            "and create a Google Doc with references.")
    ok_src = {"links": 5, "links_visited": 5, "unvisited": []}
    no_compare = "# Guide\n\n## Core concepts\n- **Superposition**: ...\n\n## References\n- [A](https://a.example/)"
    with_compare = no_compare.replace("## References", "## How the Five Sources Compare\n- *A*: for beginners\n\n## References")

    problems = draft_problems(task, no_compare, 5, ok_src)
    assert len(problems) == 1 and "comparison section" in problems[0]
    assert draft_problems(task, with_compare, 5, ok_src) == []

    read_three = draft_problems(task, with_compare, 3, ok_src)
    assert len(read_three) == 1 and "read only 3" in read_three[0]
    links_four = draft_problems(task, with_compare, 5, {"links": 4, "links_visited": 4, "unvisited": []})
    assert len(links_four) == 1 and "links only 4" in links_four[0]
    stray = draft_problems(task, with_compare, 5, {"links": 6, "links_visited": 5, "unvisited": ["https://x.example/"]})
    assert len(stray) == 1 and "x.example" in stray[0]

    # tasks that don't ask for these aren't held up
    assert draft_problems("Write a Google Doc about my trip", no_compare, 0, {"links": 0, "links_visited": 0, "unvisited": []}) == []
    assert draft_problems("Find 3 articles about bees and make a doc", no_compare, 3,
                          {"links": 3, "links_visited": 3, "unvisited": []}) == []


def test_a_draft_without_the_asked_for_comparison_goes_back_to_the_ai(client, site, fake_ai):
    """In the real loop: the person is only asked about the draft that compares, and the AI is told why."""
    bare = "# Bees\n\n## Facts\nBees make honey and pollinate flowers."
    compared = bare + "\n\n## How the sources compare\n- *Site A* is for children; *Site B* goes deeper."
    fake_ai.script = [PLAN, act({"type": "google_doc", "title": "Bees", "content": bare}),
                      act({"type": "google_doc", "title": "Bees", "content": compared})]
    tid = start(client, "Compare what bee websites say and put it in a Google Doc")
    wait(client, tid)
    client.post(f"/api/agent/tasks/{tid}/approve")
    t = wait(client, tid, until=("completed", "failed", "stopped", "waiting_for_you"))
    assert t["status"] == "waiting_for_you" and t["pending"]["kind"] == "action"
    assert "How the sources compare" in t["pending"]["preview"]                       # only the good draft reaches you
    sent_back = [s for s in t["steps"] if s["ok"] == 0]
    assert len(sent_back) == 1 and "comparison section" in sent_back[0]["detail"]
    assert "comparison section" in fake_ai.requests[-1]["messages"][-1]["content"]   # the AI was told why



def test_numbered_lists_become_real_numbered_lists():
    """Seen live: the comparison was written as "1. **Wikipedia:** ..." lines. They must become a real numbered list."""
    from agent.agent import _plain_lines, _doc_html, check_doc_structure
    md = ("## Comparison\nIntro line.\n\n1. **Wikipedia:** broad overview.\n2. **NASA:** space angle.\n"
          "   - uses the ISS\n3) **OpenStax:** textbook.\n\n## References\n- [A](https://a.example/)")
    lines = _plain_lines(md)
    assert [k for k, _ in lines] == ["h2", "p", "ol", "ol", "li2", "ol", "h2", "li"]
    assert lines[2][1] == "**Wikipedia:** broad overview."                      # the "1." becomes real numbering
    html = _doc_html(lines)
    assert ("<p>Intro line.</p><ol><li><strong>Wikipedia:</strong> broad overview.</li>"
            "<li><strong>NASA:</strong> space angle.<ul><li>uses the ISS</li></ul></li>"
            "<li><strong>OpenStax:</strong> textbook.</li></ol><h2>References</h2><ul><li>") in html
    assert html.count("<ol>") == html.count("</ol>") == 1 and html.count("<li>") == html.count("</li>")
    assert check_doc_structure(lines, html)["verified"]
