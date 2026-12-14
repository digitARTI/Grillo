# Bringing the navigator's knowledge into Grillo

Source: `accessible_ai_navigator` (Chrome extension, MIT) → Grillo (GPL-3.0-or-later).
Backup: <https://github.com/digitARTI/accessible-ai-navigator> (private), `main` at `a28ea81`.

## What this is

Grillo must become very good at using a browser. That is the goal.

The navigator was built to do exactly that, and the value of that work is not its code:
it is the knowledge earned over 35 follow-ups — what works on real sites, what the model
gets wrong, which shortcuts look clever and are not. That knowledge is what moves into
Grillo. The extension itself does not come along, and neither do most of its features.

This is a transfer of skill, not a merge of codebases.

## Why the code cannot come along

The two reach the browser through incompatible channels, and neither can borrow the other's:

- the navigator lives **inside** the browser and talks to it with `chrome.tabs.*` and
  `chrome.scripting`;
- Grillo lives **outside** it and talks to it with UI Automation through `ctypes`
  (`grillo/web.py`).

Grillo has no CDP and no websocket to the browser (verified: no `cdp`, `9222`,
`remote-debugging`, `websocket` outside tests). The extension has no way to reach UI
Automation. Porting the code would mean rewriting every browser call in Python.

Most of the navigator's 112-operation contract is browser chrome a screen reader does not
need: tabs 15, bookmarks 11, downloads 10, windows 9, find_view 11. Not worth porting.

What Grillo already has, and does not need to build:

- `web.py` — browse mode: `build()` / `build_start()` read the page tree through UIA into
  `Index.voices`, a flat list of entries with name, kind, heading level, landmark,
  tabbable. Two-step read so the first keys answer in 0.1-0.3 s.
- `app_modules/web.py` — browse mode on when Edge/Chrome is in front, off when focus leaves.
- `screen.py` — `capture()` numbers the controls of any window, browser included;
  `read_screen(find)`, `read_text(find)`, `click(number, goal)`, `look_at_screen(question)`.
- `llm.py` — the agent loop: `create_plan` / `step_done`, a step budget that grows with
  real progress, stall detection, `_compact()` dropping superseded readings, `annotate_app`
  memory of what worked in each app.

So the browser is already reachable and already looped. What is missing is the judgement.

## The knowledge to transfer

Ordered by how much it changes Grillo's behaviour. These are lessons, not features.

### 1. State the goal once, then work toward it

The navigator's TaskBrief: the goal, the entity being looked for and the notion of
"arrived" are fixed at the start instead of being re-derived at every step. Without this
the agent drifts — it forgets what it was looking for three clicks in.

Grillo's `create_plan` is the natural home for this: the mission goal belongs in the plan
step, not in a parallel structure.

### 2. Verify arrival by reading the page, never by trusting a title

The clearest lesson in the whole project, and the one that cost the most to learn. The
navigator shipped `bestResultLink` (pick the result whose title contains the entity, else
whose snippet does) and `pageIsDestination` (check the reached page). **Both were later
removed** — follow-up 35 replaced them with the model deciding from `page_role`,
`click_target` and `goal_reached`.

The hand-written heuristics were worse than letting the model judge the page. Grillo
should not grow link-matching helpers: after clicking a result it should read the page and
check it is really about what was asked.

### 3. Do not follow pagination hunting

If the entity is not in the first results, clicking "next" will not find it. The
navigator's `bestResultLink` always excluded pagination links, for this reason.

### 4. The site's own search first, the web once

Search inside the site before searching the whole web. If the site has nothing, search
the web **once**, then conclude `notfound`. The navigator's `searchSeedUrl` did exactly
this: site search → one DuckDuckGo attempt → give up. Repeated web searching just burns
steps.

### 5. Do not repeat what did not work

Grillo's prompt already says this. In a mission it matters more, because the same dead
end is reachable from several directions — the agent should know what it already tried.

### 6. `notfound` is an answer, not a failure

Reporting honestly that the site does not have it beats opening unrelated articles. The
navigator treats `notfound` as a normal terminal state.

### 7. A page is not a window

Reading a browser window with `read_screen` gives toolbar buttons, tabs and address bar
mixed with the content. The navigator's whole `READ_PAGE`/`ASK_PAGE` pair exists to
separate the page from the chrome. Grillo's `web.py` index already separates them — the
skill is using that index for reading instead of the generic control list.

## What is deliberately left out

The 112-operation contract, the overlay UI (Grillo has its own display), the Jev router
plumbing (Grillo has its own provider layer), the voice guide, and the Chromium-fork
roadmap in the navigator's `ROADMAP.md`. None of these serve the goal.

## How it lands in Grillo

Three tools beside `open_web` in `tools.py`, reusing `screen.capture()` — no new module
boundary, no state machine of their own, because `create_plan` already is one:

- **`read_page(find="")`** — reads the page through `web.build()` when the foreground
  window is a browser, returning numbered entries in the same `[N]` form as `read_screen`
  so `click(number)` works unchanged. This is lesson 7.
- **`ask_page(question)`** — answers from the page text via the existing provider and
  `read_text`, without a full screen re-read.
- **`browse_goal(goal)`** — a short report of where the mission stands: url, title,
  whether the goal looks reached, what was already tried. Lessons 1, 5, 6.

Plus the rules in `SYSTEM` (`grillo/llm.py`), in the existing voice:

- for a goal on a website, prefer the site's own search; use the web search once if the
  site has nothing;
- before saying the goal is reached, read the page and check it is really about what was
  asked — a matching result title is not enough;
- do not follow pagination looking for something that is not in the first results;
- if the site does not have it, say so.

## Work order

1. `read_page` on top of `web.build()` — smallest useful piece, testable alone.
2. `ask_page` — reuses `read_text` and the provider.
3. The prompt rules — arrival by content, site-search-first, no pagination hunting.
4. `browse_goal`, once 1-3 show what the model actually needs.
5. Bench: extend `tools/llm_bench/fake_pc.py` with a fake browser page so missions can be
   tested offline, the way the navigator's `browse-replay` fixtures do.

1-3 are the value; 4-5 are polish. Each step commits on its own on a branch off `main`.

## Open questions (answered)

- **Which browser?** `web.BROWSER` is `{msedge.exe, chrome.exe}`; the navigator was
  Chrome-only. `page.py` does not look at `BROWSER`: `web.build` reads any window with a
  UI Automation document, and says there is no page otherwise, so the model falls back to
  `read_screen`. Only Edge and Chrome are tested; Firefox is not, and the docs say so.
- **Focus.** Answered. `page.py` does not go through `WebModule` (browse mode is the
  reader's, the page is read on the assistant's thread), so leaving browse mode does not
  matter. What did matter: after a request typed in Grillo's window, Windows does not always
  give the foreground back to the browser. `_window_to_read` now skips Grillo's own windows
  (`screen.is_own`) and reads the window read before, with a test in
  `tests/test_page_windows.py`.
- **Cost.** Answered by the kept reading: `page.index` answers the same reading again for
  `FRESH` seconds while the window shows the same title, so `read_page`, `ask_page` and
  `browse_goal` in a row read the page once.

## Status

Branch `web-missions`, off `main` at `775de57`, with `main` 0.2.5 merged in on 2026-12-14. Verified on REBORN: real Chrome, a real
Wikipedia page, a real link click.

1. **`read_page`** — done. `grillo/page.py` reads a browser window as the page through
   `web.build()`, numbered like `read_screen` so `click` works on it; `find` narrows it.
   A link click navigates in the same window, but the foreground is briefly no window
   (`GetForegroundWindow` returns 0) while the browser window keeps its handle: `read_page`
   reads from the window it read before (`page._current`) and drops the cached reading when
   the window's title is no longer the one that was read, so the new page is read after the
   click. Both the reading and the click after navigation are verified on REBORN. The guards
   have their own tests (`tests/test_page_windows.py`, seven, green on REBORN).
2. **`ask_page`** — done. `page.ask()` answers a question from the text of the reading
   `read_page` kept (`_page_text`: the readable elements, each said once, up to 12000
   characters), through `understand.answer_from()`, the page half of the reader's
   question-asking: the page has already been read, so the brain answers from its text
   alone, with the same `_ANSWER` prompt and the `cervello` role as `understand.reply`.
   The plan suggested `read_text`, which reads the window: on a browser that is the
   toolbar and the tabs with the page, which is what lesson 7 is about avoiding. The
   catalog also picked up the `read_page` messages that `77a179c` added untranslated.
3. **The prompt rules** — done. Four rules in `llm.SYSTEM`, after "How you act on the
   PC": the site's own search first and the web once, no pagination hunting, read the
   page before claiming to have arrived, and say so when the site does not have it.
   Lessons 2, 3, 4 and 6; lesson 1 is `create_plan`, lesson 5 the existing "do not
   repeat an action that did not work", lesson 7 `read_page`.
4. **`browse_goal`** — done. `page.goal()` reads the page in front (the kept reading, or a
   fresh one if stale) and asks the model whether the goal looks reached, what the page
   shows, and what is still missing if it is not, through `understand.goal_from()` with the
   `_GOAL` prompt. The tool takes an optional `tried` parameter the model fills with what it
   already attempted, so the answer does not repeat a dead end. Lessons 1, 5, 6. The plan
   suggested a brain-side tool reading `Brain._journal` and `Brain._plan`, but the tools.py
   approach with an explicit `tried` parameter is simpler and covers the same lessons.
5. **Bench** — done. `FakePc` fakes the browser, so the missions run in the bench offline:
   `web.build` answers the fake app's page (its texts as `_TEXT`, its links as `_LINK`, in
   the shape `web.py` reads from the browser; even an empty tab has a voice, its title, so
   the reading never waits; the other apps have no page), `web.window_title` follows the
   window so the freshness guard of `page.index` notices the navigation, `web._with_patience`
   is a single attempt (the page is already there) and `provider.client` is the scripted
   model, because ask and goal go through the provider, not through `llm`. Five checks:
   three level 3 (read the portal, navigate to the holidays page and ask it, judge a goal
   with `browse_goal`) and two level 2 (read the page instead of the window, click the
   link the page shows). Verified on REBORN with a standalone script, 17/17: reading,
   navigation by click, the new page read after it, and ask/goal with a stub model that
   records what it was asked. CI never enters `FakePc`, so the seams are tested there too.
   One fix along the way: Outlook and Settings have a `page` attribute too — a section
   name, not a site — so the fake build asks for a dict.
