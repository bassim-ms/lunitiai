# lunitiAI Design System: "Ledger"

Calm, document-like, editorial. The interface should feel like a well-kept notebook of the work lunitiAI does for
you, not a dashboard. Source of truth for tokens: `ui/src/index.css`. Components: `ui/src/components/`.

## 1. Principles

1. **Answer three questions first:** *What needs me? What's running? What got done?* Everything else is secondary.
2. **Plain language first, details one click deeper.** Never show tokens, latency or model names on primary screens.
3. **Colour means status, nothing else.** Neutral by default; colour appears only to say *needs you / running / done / problem*.
4. **One column of attention.** Main content sits in a readable column (max 760 px on Home); side panels hold context.
5. **Honest UI.** Never show a control that doesn't really work. If a capability isn't built yet, say so plainly.
6. **Accessible as built.** Real buttons and labels, visible focus, 44 px targets for primary actions, 4.5:1 text contrast.

## 2. Tokens

### Colour (light, default)
| Token | Value | Use |
|---|---|---|
| `--bg` | `#FFFFFF` | Page |
| `--bg-subtle` | `#FAFAF9` | Sidebar, chips |
| `--bg-muted` | `#F2F2EF` | Selected nav, code blocks |
| `--line` | `#E8E8E5` | Dividers, card borders |
| `--line-strong` | `#D6D6D1` | Inputs, secondary buttons |
| `--text` | `#16171A` | Primary text |
| `--text-2` | `#5B5F66` | Secondary text (6.3:1) |
| `--text-3` | `#6B6F76` | Meta text, timestamps (5.2:1) |
| `--accent` | `#2747D6` | Primary action, links |
| `--needs` / `--needs-bg` / `--needs-line` | `#8A5300` / `#FFFBF3` / `#EBD9B8` | Needs you (amber) |
| `--running` / `--running-bg` | `#1F44C0` / `#EDF1FC` | Running (blue) |
| `--done` / `--done-bg` | `#1E6B3E` / `#EEF6F1` | Done (green) |
| `--problem` / `--problem-bg` / `--problem-line` | `#A3261B` / `#FDF3F2` / `#E3C6C2` | Stopped / failed / destructive |

A dark variant (`.dark`) maps the same tokens; components never use raw hex values.

### Typography
* **Geist** for everything; **Geist Mono** only for times, file names, IDs and numbers in tables.
* Scale (px): `12.5` meta · `13` labels / section caps · `14` small · `15` body · `16` lead · `18` card title ·
  `22` sub-page title · `30` page title (H1). Line height 1.5 for text, 1.15 for titles. Titles `-0.02em`.
* Section headings are **small caps-style labels** (13 px, 600, `0.06em`, uppercase) coloured by status when they
  introduce a status group (Needs you = amber, Running now = blue, Done today = green).

### Space, radius, elevation, motion
* 4 px grid. Common gaps: 6 · 10 · 14 · 22 · 32 · 44. Page padding 56/48 desktop, 20 mobile.
* Radius: `8` controls, `10` buttons & inputs, `14` cards.
* Elevation: almost none. Cards are separated by borders; only the composer has a 1 px soft shadow.
* Motion: 120 ms ease-out for hover/focus colour changes only. No decorative animation. Running status may pulse its dot.

## 3. Components

| Component | Variants / notes |
|---|---|
| **Button** | `primary` (accent fill), `secondary` (white, strong border), `ghost` (text only), `danger` (problem colour). Heights 44 (default) / 36 (compact). Loading state shows a spinner and keeps width. |
| **Field** | Label above, hint below, error in problem colour. Wraps Input, Textarea, Select. |
| **SectionLabel** | Uppercase small heading + count, optional status tone and trailing link. |
| **Panel** | Bordered card, radius 14, padding 20–24. Tone `needs` uses needs-bg + needs-line. |
| **StatusText** | Coloured text + dot for run/step status, using plain words ("Waiting for you", "Finished", "Stopped"). |
| **ListRow** | Time (mono) · sentence · trailing link. Hairline dividers. Used for activity and history. |
| **StepList** | Numbered (`01`), step sentence, step kind in plain words (*AI decides · Check · You decide · Recorded*). The `ask` step is highlighted in the needs tone. |
| **ApprovalCard** | Title (the question), context line, preview block (the AI's answer), Yes / No buttons, optional note, source + time. |
| **Composer** | Large single-line input with label above, primary button inside the box, suggestion chips below. |
| **EmptyState** | One sentence on what will appear here + the action that makes it appear. Never decorative illustrations. |
| **Notice** | Inline message: `info`, `problem`. Used for "not connected to AI" and errors. |
| **Switch** | On/off for automations (label "On" / "Off" visible, not colour alone). |

## 4. Patterns
* **Page header:** H1 + one sentence of explanation; primary action right-aligned.
* **Detail pages:** back link above the title; main column + side panel (`flex-wrap` so it stacks on narrow screens).
* **Technical details:** behind a tab or "Technical details" disclosure; tables use mono for numbers.
* **Errors:** say what happened, what was (not) changed, and what to do next. Never just an error code.

## 5. Voice and tone
* Speak like a calm, capable assistant: short sentences, active voice, no jargon.
* lunitiAI refers to itself by name in logs ("lunitiAI tried again"), and to the user as "you".
* Prefer verbs a non-technical person uses: *ask, check, wait for your OK, record, stop*, not *execute, invoke, payload*.
* Always say when something **didn't** happen: "Nothing else was done." "Nothing was changed."

| Instead of | Write |
|---|---|
| Execution failed (provider_error 502) | The AI service had a problem on its side. lunitiAI stopped here. |
| Workflow run awaiting approval | Waiting for your OK |
| Verification failed: contains_any | Stopped: the answer didn't include a valid category. |
| Executions | Activity |
