# DESIGN.md

Visual and interaction design contract for Falousi (`web/`), rebuilt around UI/UX science (WCAG 2.1 AA+ / APCA Lc≥60–90 contrast, layered neutral surfaces, 8pt spatial rhythm, 12px typography floor, Hick's & Fitts's laws, Doherty threshold motion, and bilingual Arabic RTL / English LTR clarity).

## 1. Visual Identity & Color Tokens ("Precision Financial Workbench")

- **Achromatic chrome, deliberate data hue:** Navigation, containers, and primary actions use neutral alabaster/obsidian surfaces and high-contrast ink. Color is reserved for financial data series, pace status, and focus rings.
- **Light Mode (`[data-theme="light"]`):**
  - Ground: `#f5f5f2` | Surface: `#ffffff` | Raised: `#efefeb` | Elevated: `#ffffff` | Active: `#e6e7e2`
  - Borders: `--border: #e2e3dd`, `--rule: #ecece7`, `--control: #c6c8c0`
  - Ink tiers (AA+): `--ink: #111311`, `--muted: #4b504b`, `--faint: #5e635d`
  - Primary Action: `--primary: #121412` / `--on-primary: #ffffff`
  - Brand (Nile Emerald): `--brand: #0a6b60` / `--on-brand: #ffffff` (6.4:1), `--brand-soft: #e3f4f0` / `--brand-ink: #074740` (9.4:1)
  - Semantic Status: `--positive: #137345` (`--on-positive: #ffffff`, soft `#e2f6eb` / `#0a4227`), `--warning: #9a4708` (soft `#fef5da` / `#663006`, border `#f3cf7a`), `--negative: #b91c24` (`--on-negative: #ffffff`, soft `#fdeaea` / `#7a1218`)
- **Dark Mode (`[data-theme="dark"]`, default):**
  - Ground: `#0b0d0c` | Surface: `#131615` | Raised: `#1b1f1d` | Elevated: `#222725` | Active: `#272d2a`
  - Borders: `--border: #252a27`, `--rule: #1c201e`, `--control: #3a413d`
  - Ink tiers (AA+): `--ink: #f3f5f3`, `--muted: #adb4af`, `--faint: #8b938e`
  - Primary Action: `--primary: #f3f5f3` / `--on-primary: #0b0d0c`
  - Brand (Nile Emerald): `--brand: #3fd0bc` / `--on-brand: #05201c` (10.6:1), `--brand-soft: #0f2c28` / `--brand-ink: #7ae5d6` (10.2:1)
  - Semantic Status: `--positive: #3cc47c` (`--on-positive: #052113`, soft `#112a1d` / `#72e3a4`), `--warning: #e8ae3f` (soft `#2b2110` / `#f5cc73`, border `#5f4719`), `--negative: #f06a74` (`--on-negative: #1f0608`, soft `#2e1518` / `#f8989f`)

## 2. Self-Hosted Typography, Type Floor & BiDi Rules

Strict `Content-Security-Policy` (`default-src 'self'`, `script-src 'self'`) prohibits third-party CDNs and inline `<script>` tags.
- **Anti-FOUC bootstrap:** External `web/public/boot.js` (`<script src="/boot.js"></script>` in `<head>`) synchronously applies saved `lang`, `dir`, `data-theme`, and `meta[name="theme-color"]` before first paint.
- **Primary UI & Arabic/English Text:** `IBM Plex Sans Arabic` (`arabic` + `latin` weights `400`, `500`, `600`, `700`; duplicate `ibm-plex-sans/latin-*` imports removed).
- **Tabular Figures, Codes & IDs:** `IBM Plex Mono` (`400`, `500`, `600`; `font-variant-numeric: tabular-nums lining-nums`).
- **12px Typography Floor:** All standard UI DOM text is `>= 12px` (`text-xs` minimum; compact `10–11px` labels allowed strictly inside dense React Flow canvas node badges).
- **Direction & BiDi Rules:**
  - Arabic defaults to `<html lang="ar" dir="rtl">`; English switches immediately to `<html lang="en" dir="ltr">`.
  - Hierarchical categories (`A › B`) and directional arrows (`→`, `↗`) flip cleanly in RTL via `inline-block rtl:rotate-180`.
  - Numeric values and ISO dates (`YYYY-MM-DD`) isolate cleanly with `<bdi dir="ltr">`.

## 3. Navigation, Layout Hierarchy & Accessibility Contracts

- **Desktop (`248px` sticky sidebar):** Brand header + primary full-width **`+ New Entry`** button + `⌘K` search pill; **Core** (`Home`, `Entries`, `Charts`, `Planner`), **Organize** (`Categories`, `Investments`, `People`, `Chat`), and a hairline-separated **Footer Utility Strip** (`Inbox` with live badge, `Import`, super-admin `Traces`/`Admin`, `Settings`, user/sign-out, lang/theme toggles). Nav items trigger hover/focus chunk + API prefetch (`prefetchRoute`).
- **Mobile (`< 768px`):** Outer `pt-safe` header wrapping an inner `h-[52px]` bar (44×44px menu & search buttons, no duplicate top `+ New`) + 5-slot thumb-zone **Bottom Dock** (`Home`, `Entries`, elevated primary **`+`** pill, `Planner`, `More` drawer trigger with live inbox dot), all `>= 44px` tap targets.
- **Home Hero:** Single unmistakable focal point — eyebrow mode/pace badge, oversized tabular remaining EGP figure (`text-4xl sm:text-[42px]`), 8px semantic progress bar with inline spent/budget totals, and a 3-metric hairline footer strip (Daily safe pace, Days left / Runway, Liquid balance) aligned to logical start in both RTL and LTR.
- **Surfaces, Radii & Motion:** `12px` panels (`--radius-panel`), `8px` controls (`--radius-control`), subtle `--shadow-card` / `--shadow-float` elevation, hairline CSS-grid `DividedStrip` (`gap-px bg-rule`), snappy motion (`120ms` fast / `150ms` view fade & sheet entrance), and `.skeleton-shimmer` loading placeholders (with `prefers-reduced-motion` respected).
- **Overlays & ARIA:**
  - `HelpPopover`: `w-5 h-5` visible dot with `-inset-2.5` touch hit area, closes on `Escape` and outside `pointerdown`.
  - `Sheet`: portaled to `document.body`, locks `document.body.style.overflow`, traps `Tab`/`Shift+Tab` focus and restores focus on close, localized `aria-label={t.close}`.
  - No nested interactive controls inside `role="button"`; destructive confirmations use accessible inline controls (`bg-negative text-on-negative`), never `window.confirm()`.

## 4. Speed & Privacy Constraints

- **Zero disk persistence of financial data:** Client SWR cache (`web/src/api/cache.js`) lives strictly in JS memory (`Map`), with generation-guarded `clearApiCache()` on 401 and sign-out.
- **Code-splitting budgets:** `react` (+ `clsx`) isolated from lazy `clerk`, `xyflow`, and `charts-vendor` chunks; Home renders a zero-dependency interactive SVG `HomeBurnChart` (~7.3 kB raw / 2.8 kB gz) with zero Recharts import; Service Worker `v4` uses cache-first for immutable `/assets/*`.
