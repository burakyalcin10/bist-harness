# CLI answer page — clickable evidence like the web UI — design

CSE-481 Engineering Economics — Educational use only. Not investment advice.

## Intent

In the web UI every `[E4]`-style label in an answer is a link: it scrolls to the evidence
card (the evidence sentences, the card's chart, the tool it came from). In the `bist` CLI the
same labels are plain text and lead nowhere. Burak wants all of it in the CLI too — "at least
clickable, every piece printed in an HTML page". Approach A (chosen by Burak, 30 Nov 2026): for
every answer the CLI writes one self-contained HTML page that mirrors the web UI's result
stage, and the terminal links to it — one "open the full answer" link, and every `[E#]` in
the answer opens the page at that card.

## Goals

1. After every answer, write `runs/cli-pages/<analysis_id>.html` (outside git, like
   `runs/cli-charts`). The page shows, from the same view the CLI already builds
   (`ui.view.build_view`, kept on `session.last_view`):
   - header: question, outcome (`outcome_tr`), model, reference date, data until, analysis id;
   - the answer paragraphs (with `answer_headings` as headings for research runs) where each
     badge segment is a link to its card (`href="#<card_id>"`), styled committed / observed
     like the web UI; a label with no card is a plain grey badge with a title, as on the web;
   - the main chart (the price series `cli.commands.main_series` already computes for the
     terminal chart, else `view["main_chart"]`), drawn with the web UI's `charts.js`;
   - every evidence card in `view["cards"]` order: `id = card_id`, its labels, title,
     `kind_tr`, caption, its chart (`charts.js`, hover values, "Show as table"), its evidence
     sentences each with its label badge, and the tool name;
   - evidence that has no card (`card_id` null) listed under "Evidence without a card" so
     every label in `view["evidence"]` appears somewhere on the page;
   - the steps (`view["steps"]`: label and status) and the notices (`view["notices"]`), and
     the disclaimer and source line (as the chart page).
   Hovering or focusing a badge highlights its card; clicking scrolls to it and focuses it;
   `:target` also highlights it (so a link that arrives with `#card-…` shows the card).
2. Terminal (colour on, TTY), under the answer (after the chart, before the Notes panel):
   one line `↗ Open the full answer (N evidence · M cards)` as an OSC 8 link to the page.
   Every `[E#]` badge in the answer panel that has a card becomes an OSC 8 link that opens
   the page at that card. `/evidence` labels get the same links.
3. Plain mode, `--no-color` and pipes: no escape codes; one line `Full answer: <path>`
   (repository-relative, as "Chart saved:" is today).
4. `/open` opens the last answer's page in the default browser (`os.startfile`), writing it
   first if it is missing; with no analysis it prints the existing "no analysis" line.
5. `--ask` (one-shot) also writes the page and prints the plain `Full answer: <path>` line.

## The fragment problem (Windows)

Windows Terminal opens OSC 8 links through the shell; for `file://` URLs Windows may drop the
`#fragment`, so the browser would open the page at the top. Rule: a badge link never points
at `page.html#card-…` directly. For every card the CLI also writes a tiny redirect file
`runs/cli-pages/<analysis_id>.<card_id>.html` containing only
`<meta http-equiv="refresh" content="0; url=<analysis_id>.html#<card_id>">` (plus charset,
title and the disclaimer comment); the browser follows it with the fragment intact. The
"open the full answer" link points at the page itself. This must be checked once in a real
Windows Terminal + default browser before calling the feature done.

## Non-goals

- No change to `ui/*` (read-only: `charts.js`, `charts.css`, `app.css`, fonts), the web UI,
  prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, training data,
  harness decisions.
- No server, no live updates, no human-review form or replay button on the page (the CLI
  keeps `/review` and `/replay`).
- No change to the answer text or the evidence: shown text is never rewritten.
- The existing per-chart pages (`runs/cli-charts/*.html`) and `/chart` stay as they are.

## Anti-goals

- A page that looks or reads differently from the web UI's result stage for the same
  analysis (badges, card order, card contents must match the view).
- Any network request or remote asset; any endpoint address on the page.
- An `[E#]` link that opens the page but not at the card.

## Constraints

- Self-contained like `cli/page.py`: scripts, styles and the UI font inlined (`data:` URIs),
  CSP `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src
  data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'`. The view
  is embedded as JSON in `<script type="application/json">` with `<`, `>`, `&` escaped, and
  rendered with `textContent` / `createElement` only (answer and evidence text are model and
  data text).
- Reuse `cli/page.py`'s helpers (`_fonts`, `_json`, `STATIC`, `CSP`, `DISCLAIMER`); the card
  and badge look should come from the web UI's own rules (reusing the `app.css` rules for
  the card and badge classes, with its font URLs inlined, is acceptable; copying the look by
  hand is acceptable if it matches).
- Writing the page is fail-soft: any error prints one muted line ("The answer page could not
  be written (…)"), the answer and chart are unaffected, and no link is printed; a partial
  file is removed. The page is rewritten each time the same analysis is shown.
- TDD; explicit `git add <paths>`; commits end with the Co-Authored-By trailer. No IP,
  hostname, device name or tailnet suffix in any file. No push, merge or tag without asking.
- Docs: `docs/demo.md` (the answer page, `/open`), decision K-159 "Bekliyor".

## Settled after the builder check (controller's calls)

1. **Steps** are listed plainly (label and status); a badge highlights its card only.
2. **No analysis id** (stopped run, model unavailable before an id exists): no page, no link,
   no line. File names reuse the `_chart_path` sanitising (`[^A-Za-z0-9_-]` → `_`) for the
   id and the card id, and the redirect's `url=` uses the sanitised page name.
3. **Where the link line goes:** right after the answer block, in every path — after the
   chart when one is drawn, before the Notes panel when there is one, otherwise right after
   the answer panel. `--ask` follows the same rule as a session: an OSC 8 link on a colour
   TTY, the plain `Full answer: <path>` line otherwise (this replaces Goal 5's "plain").
4. **Windows fragment check:** not a gate for implementation. The controller asks Burak to
   Ctrl+click one badge in Windows Terminal; if the redirect also loses the card, badge
   links fall back to the page itself and K-159 records it.
5. **Terminal badges** link to the redirect files `<id>.<card_id>.html`; badges **on the
   page** link to `#<card_id>`.
6. **Rewrite:** before writing an analysis's page, delete its old `<id>.*.html` redirect
   files; on any failure remove the page and every redirect written in that attempt.
7. **Main chart** is drawn once above the cards, as on the web UI; no deduplication with a
   card's chart.
8. **`/open`** uses `os.startfile`, falling back to `webbrowser` like `_open_png`.

## Approaches considered

- **A — one answer page per analysis + terminal links into it (chosen).** Everything the
  web UI shows for a result, offline, linked from every badge.
- B — terminal only: `[E#]` opens that card's chart page, `/evidence 4` prints the card.
  Smaller, but evidence without a chart leads nowhere and nothing is in one place.
- C — open the live web UI for the analysis. Needs the UI server running and UI changes;
  rejected.

## Left to the builder

CSS details within the web UI's look, the page layout order between steps and notices, the
exact wording of the plain-mode line (keep "Full answer: <path>"), and how the terminal link
line is styled (match the existing chart link line).
