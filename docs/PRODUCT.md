# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Single owner (Ahmed, AI engineer in Cairo, Egypt, timezone `Africa/Cairo`), using the web app daily on both mobile (one-thumb quick logging and checking on the go) and desktop (deep review, monthly planning, scenario comparison, and Thndr portfolio tracking).

## Product Purpose
Answer two questions with almost no effort: "How much can I still spend freely this month?" and "When can I buy this without guilt?"
Logging an expense takes under 5 seconds via Egyptian-Arabic voice note, typed phrase, screenshot, or quick form—returning the saved item and remaining free-to-spend balance immediately without asking for categories or extra fields.

## Positioning
Unlike multi-field expense trackers that require manual categorization on every transaction, Falousi tracks one headline monthly free-to-spend number in EGP while silently deriving categories, pace projections, shared-money person balances, goal set-aside readiness dates, income runway paths, and AI coaching in the background.

## Operating Context
- Bilingual interface: Arabic (`rtl`, default, Egyptian colloquial copy with Latin digits and thousands separators) and English (`ltr`), switchable at any time.
- Dual-device workflow: installed mobile PWA for <5s voice/text capture and quick checks; desktop browser at 1440px+ for reviewing ledgers, adjusting the monthly split, comparing runway paths, and reviewing Thndr holdings and AI proposals.
- Strict privacy and security: single password login (salted scrypt in Key Vault), `HttpOnly; Secure; SameSite=Strict` cookie, origin verification on writes, no persisted audio or screenshots, and integer piaster math (`amount_pt`) in code.

## Capabilities and Constraints
- **8 Core Views**: Home (free-to-spend headline, pace guidance, accounts, top goals, recent entries, AI insight), Entries (monthly/all ledger, search & filters, inline/sheet edit & delete, CSV export), Charts (On-Track cumulative spend vs pace, 12-month history vs budget, Category limits, Top Notes, Net Worth history), Planner (Goals, Monthly Split editor with live unassigned balance, side-by-side Paths with -20% investment stress test), Investments (Thndr holdings by Stock/Fund/Gold, weighted-average cost & realized/unrealized P&L, trade & valuation forms, screenshot reader), People (shared-money running balances, forgive/keep settlement), Inbox & Activity (AI proposals, agent runs with per-run undo, agent notes, monthly AI USD cap), and Settings (language, theme, monthly budget, accounts, category limits, owner profile).
- **Persistent Quick-Capture**: Voice recording (16 kHz WAV in-browser), natural-language text/ask input, Thndr/receipt screenshot upload, pending confirmation prompt (Yes/No), and detailed entry form accessible from any screen (plus `⌘K` / `/` command palette on desktop).

## Brand Commitments
- Name: **فلوسي / Falousi**
- Visual direction: **Achromatic Ledger + Framed Sheet** with Egyptian Pound Emerald (`#0d6b62` light / `#5fcabc` dark) reserved strictly for the primary data series, free-to-spend meter, and active semantic signals; monochrome chrome, 1px hairline borders, tabular figures (`tabular-nums`), and both Light and Dark themes.

## Evidence on Hand
- Live Azure Table Storage backend (`falousi/webapi.py`, `falousi/core.py`, `falousi/planner.py`, `falousi/investments.py`, `falousi/agent.py`) with full unit and integration test suites (`tests/test_web.py`).

## Product Principles
1. **Under-5-second capture**: Voice and text logging is always one tap or keystroke away and never blocks on optional fields.
2. **One headline number first**: The remaining free-to-spend EGP balance and daily safe pace lead the hierarchy.
3. **Code does the math**: Every total, balance, share, and projection is computed deterministically in piaster integers; numbers align digit-for-digit in tabular figures.
4. **Adaptive native craft**: Desktop uses a full multi-column workspace and sidebar; mobile folds into thumb-zone navigation and spring sheets with zero web-in-a-browser tells.
