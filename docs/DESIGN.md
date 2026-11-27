# Design: choosing a direction

Three directions were mocked up (Home + Recipe screen each) on a private design canvas. Direction A (Ledger) was
chosen, and later recoloured to the current "Marble" palette (enamel marble white with baby blue, green and orange).

All three use the same content, so you compare **design**, not features. They differ in structure as well as style.

| | A · Ledger | B · Workbench | C · Night Shift |
|---|---|---|---|
| Feel | Calm, document-like, editorial | Warm, friendly, tactile | Dark, focused, "control room" |
| Home layout | One prioritised column: *Needs you → Running now → Done today* | Big "what should lunitiAI do?" hero + three side-by-side lanes | Decisions + jobs on the left, **live activity stream** on the right |
| Recipe screen | Numbered steps as a clean list, permissions in a side panel | Steps as cards on a vertical track, "It can / It asks first / It never" | Dense step list + a **test-run panel** showing what each step would do |
| Navigation | Left sidebar | Top bar with pill tabs | Slim icon rail |
| Type | Geist (+ Geist Mono for times and file names) | Bricolage Grotesque headings + Figtree text | IBM Plex Sans + Plex Mono |
| Best for | Non-technical users who want calm and clarity | Consumer feel, approachable, most "plug and play" | Power users who want to watch the machine work |

Shared rules in every direction:
* Colour only means status: **amber = needs you**, **blue = running**, **green = done**, **red = stopped/problem**.
* A visible **Stop** control on every screen.
* Plain language first; technical details one click deeper.
* Real buttons, labels and 44 px touch targets (accessible as drawn).

You can also mix: e.g. A's layout with C's live activity panel, or B's recipe screen inside A.

Once you choose, the next step is the design system document (tokens, components, voice and tone) and then the
new UI built on top of the Phase 0 engine.
