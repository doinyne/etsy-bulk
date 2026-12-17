# Etsy bulk tool: context for Claude Code

## What this is
A command-line tool, `etsy_bulk.py`, for the Etsy shop **TheLeopardsPrints**. The shop sells about 447 wall-art prints, made by the print partner PrintShrimp, plus digital downloads.

The owner edits listings in spreadsheets (CSV) and the tool syncs them with Etsy through Etsy Open API v3.

Long term, this is the first piece of a possible "one-stop shop" app for Etsy sellers: bulk listing management, trend research, AI design and print-partner order routing. For now, **the scope is this tool, for this one shop.**

## Commands
| Command | What it does |
|---|---|
| `auth` | OAuth 2.0 with PKCE: a local callback server on `http://localhost:3003/oauth/redirect`. Saves `tokens.json`. |
| `export` | Downloads all listings in every state (active, draft, inactive, expired, sold out), shop sections and each listing's inventory. Writes `listings.csv` (one row per listing) and `variations.csv` (one row per product or variation: price, quantity, sku, is_enabled). Saves a snapshot to `backups/latest_export.json` and a timestamped copy. |
| `apply [--go]` | Compares the CSVs with the snapshot. Changes to listing details go through `PATCH /shops/{shop_id}/listings/{id}`. Price, quantity and SKU changes go through `PUT /listings/{id}/inventory`, with the full product set rebuilt from a live GET. Without `--go` it's a dry run. |
| `create [--go]` | Reads `new_listings.csv`: template_listing_id, title, description, tags, section, and image paths separated by `\|`. Copies the template's setup, then runs `createDraftListing`, `PUT inventory` and image uploads. Always creates drafts. |
| `delete [--go]` | Reads `delete_listings.csv`. Runs `DELETE /listings/{id}` after the user types `DELETE <n>` to confirm. |

## Packaging
- Running with no command (`python etsy_bulk.py`, or double-clicking the packaged app) shows a numbered menu for the non-technical owner. It asks for the Etsy keys on first run and always previews before sending. User-facing hints come from `hint()`, so they read right in both the menu and the CLI.
- `python build.py` runs the tests, then PyInstaller `--onefile`, and zips the app with README.md as Guide.txt into `dist/`. It builds for the current OS only. `.github/workflows/build.yml` builds the Windows and Mac versions. The app is unsigned, so the README explains the Windows SmartScreen and Mac Gatekeeper warnings.
- The packaged app keeps its files in `~/Documents/Etsy Bulk Tool` (`app_home()`); the script keeps them next to itself.

## Design rules (keep these)
- **Dry run by default.** Nothing writes to Etsy without `--go`.
- **Never overwrite newer changes.** `apply` checks that a listing's live inventory, and the live value of each detail field being edited, still match the snapshot, and skips it if not.
- **Log every write** to `logs/*.csv`. Back up on every export.
- **Pace requests:** 0.15 s between calls (Etsy allows about 10 per second), with retries on 429 and 5xx errors. Refresh the token on expiry and on a 401.
- **Validate before sending:** title of 140 characters or fewer, 13 tags or fewer, each tag 20 characters or fewer, price of £0.20 or more, quantity 0 to 999.
- **Write for a non-technical user.** Messages must be plain English.
- **Give forms and text room to breathe.** No boxes inside boxes, labels above fields on long forms (`.page.roomy` in `web/os.css`), clear gaps between sections, and nothing touching an edge. Check at computer and phone sizes, in both looks.

## Etsy API notes
- Base URL `https://api.etsy.com/v3/application`. The `x-api-key` header is `keystring:shared_secret`. Auth is `Bearer <access_token>`; the token's prefix before the `.` is the user_id.
- GET inventory returns prices as `{amount, divisor, currency_code}`. PUT needs a float. See `inventory_to_put_body()`.
- Physical listings need `readiness_state_id` (processing profile) on create and on each offering.
- `price_on_property`, `quantity_on_property`, `sku_on_property` and `readiness_state_on_property` must stay consistent with the products array.
- App tier: a **Seller App** covers this tool, which is for the owner's shop only. Serving other sellers would need a Personal App, then Commercial Access.
- Etsy's AI rules (Oct and Nov 2026) ban mass-automated listings made without individual human input. Keep a human review step, e.g. drafts that the owner publishes.
- Docs: https://developer.etsy.com/documentation

## Testing
- **It has never run against the live Etsy API.** Expect the first real run to reveal field-name or format differences, so fix those from the API's actual responses, and then fix `tests/fake_etsy.py` to match so the tests keep describing the real API. Its guesses about Etsy are marked `ASSUMPTION`.
- `tests/fake_etsy.py` is a pretend Etsy shop. It answers the same HTTP calls (swapped in for `requests.Session` and `requests.post`) and enforces Etsy's rules: the API key, tokens, price format, `readiness_state_id` and `*_on_property` consistency. The sample shop covers every case: sizes, size x frame, one price for all sizes, no sizes, a digital download, every listing state, and unicode.
- Run the tests with `.venv/bin/python -m pytest -q` (install with `pip install -r requirements-dev.txt`). Every behaviour in "Design rules" has a test: add one with each change.
- `python tests/demo_shop.py <command>` runs the real CLI against a 447-listing pretend shop kept in `demo/`, for trying the CSVs by hand. `reset` starts it again.
- `python etsy_web.py [--demo]` serves the desktop UI ("BatchwiseLab", live at batchwiselab.com; called LeopardOS until December 2026, so internal names such as `LOS`, the `leopardos` server and the `leopardos_session` cookie keep that name; the logo comes from `tools/brand.py`; vanilla JS in `web/`, no build step) on 127.0.0.1 with a per-run token. Themes: the classic 97 base styles (default) and `html.t26` (with `html.dark`); `html.pocket` (narrow or short screens) makes windows full-screen for phones and hides window title bars (no top bar at all; close windows from Start) and turns the taskbar into six tabs. The five everyday apps are pinned to the taskbar (`pin: 1..5` in `LOS.register`; `owns` claims their sub-windows); Start (`fillStartMenu`) has open windows, coming-soon apps, Help, About and Shut Down. On phones the keyboard opens only for a field the person taps and closes when they tap elsewhere or press Done (`LOS.focus` and the keyboard section of `web/os.js`: use `autofocus: true` or `LOS.focus`, never `.focus()`, for text fields; give number fields an `inputmode`); new pages start at the top (`LOS.toTop`). There are no desktop icons or tray. Safe-area insets (`--safe-*`) keep clear of the iPhone notch and home bar. `python tools/iphone.py` boots an iOS simulator (`xcrun simctl`) and opens the UI in its Safari. All colours go through CSS variables in `web/os.css`. It drives the same engine functions as the CLI; `tests/test_web.py` covers its API. `--demo` uses the pretend shop in `demo/` (or `--demo-folder PATH`). On a server it runs behind Caddy with `--password-file` and `--public-host` (log-on page, session cookie, lockout after 5 wrong passwords; logins are kept as fingerprints in `logins.json` beside the password file, so updates don't log anyone off; `tests/test_web_login.py`). `/privacy` (`web/privacy.html`) is public and linked from the log-on page; keep it true to what the tool stores, asks Etsy for and sets in the browser (`tests/test_privacy_page.py`). **Library** (`web/library.js`, `etsy_library.py`, `tests/test_library.py`) stores artwork, design files, text and fonts unchanged in `library/` in the work folder; uploads are streamed as the raw request body (200 MB a file, 5 GB in all when hosted), the browser makes the previews, and only the types in `SHOWN` are ever displayed (the rest download), with a sandbox policy so an SVG can't run scripts. Add Listings picks photos from it with `LOS.pickFromLibrary`; print-sized pictures are shrunk in the browser to a 2000-pixel short side before `/api/upload`, so the print file never goes on Etsy. **Design Studio** (`web/studio.js`, `etsy_ai.py`, `tests/test_studio.py`) makes pictures with the user's own AI account (OpenRouter, OpenAI, Gemini, or any address that copies OpenAI's `/images/generations`). It writes text too (`kind: "text"`, the `write` method of each AI in `MAKERS`; Claude only writes), which also powers "Improve my words". An AI is offered for pictures or text by whether it has `make` or `write`. All raw HTTP, so the app needs no extra packages. Keys live in `ai.json`, are never sent to the page and can't be connected on a server (shared password); `--demo` adds a free Practice AI. A request that makes a picture is never retried (it could charge twice). Pictures wait in `studio/` until saved to the Library (which records `made_with` and `prompt`) or thrown away. It has never run with a real key: the request formats come from the companies' docs of December 2026. **Add Listings** (`web/wizard.js`) copies a template listing, or makes one from scratch (`web/scratch.js`, `eb.scratch_listing`, `tests/test_scratch.py`): sizes use Etsy's custom property 513, the choices come from `Etsy.setup()` (kept an hour in memory) and the last ones used are in `LOS.prefs.newListing`. Both ways go through `eb.create_drafts`. `web/photos.js` is the add-photos box, shared with a listing's Photos tab; photos added to an existing listing wait in `new_photos.json` (`eb.plan_photos`, `tests/test_new_photos.py`) and are sent before its other changes, so a draft can get its photo and go live in one send. The UI shows `original_state` (what Etsy has), never the status asked for. `web/preview.js` shows a listing's photos and draws the buyer's view for the from-scratch check; photo links must be on etsystatic.com. **Edit descriptions** (`web/descriptions.js`, `tests/test_descriptions.py`, which needs Node) lists lines the selected listings share so they can be ticked out, adds text, and lets each result be edited by hand. Start-menu apps that aren't "coming soon" use `tool: true` to sit at the top. `PUBLIC_FILES` lists what is served without logging on. `tools/gcp/deploy.sh` sets that up on a GCP e2-micro (project `leopardos-4856`, us-east1-b, demo shop only). Not yet in the PyInstaller build (it would need `--add-data web` and the fake shop for demo mode).
- `etsy_bulk.set_workdir()` points every file at one folder. Tests and packaging use it. API waits go through `etsy_bulk.pause()`.
- Never commit `config.json`, `tokens.json`, `ai.json`, `studio/`, `backups/`, `logs/` or `demo/`.

## Ideas for next steps (owner to choose)
- Bulk find and replace across titles, descriptions and tags from the command line, e.g. `replace --field tags --find X --with Y`.
- Set listings live from the CLI, e.g. `publish <ids>`, with a fee warning.
- Upload digital download files in `create`.
- Trend research (EverBee API). Parked for now.
- Design Studio: start from an existing picture, enlarge for print, and a one-click OpenRouter log-in (OAuth PKCE).
