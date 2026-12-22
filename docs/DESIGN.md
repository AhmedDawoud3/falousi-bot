# DESIGN.md

Visual and interaction design contract for Falousi (`web/`), built with **Aceternity UI craft (Refined Fintech) → shadcn/ui patterns → Base UI (`@base-ui/react`) accessible primitives**, **Tailwind CSS v4** (`@theme inline`), **OKLCH Color System v3**, and **strict TypeScript** (`strict: true`, `allowJs: false`, `erasableSyntaxOnly: true`).

## 1. Visual Identity & Color Tokens (Color System v3 — OKLCH Perceptual Palette)

- **Achromatic chrome, deliberate data hue:** Navigation, containers, and primary actions use harmonized emerald-slate/obsidian neutral surfaces and high-contrast ink. Color is reserved for financial data series, pace status, and focus rings.
- **Light Mode (`[data-theme="light"]`):**
  - Ground: `#f3f5f3` | Surface: `#fbfcfb` | Raised: `#eaeeeb` | Elevated: `#ffffff` | Active: `#dfe5e1`
  - Borders: `--border: #dce2de`, `--rule: #e7ece9`, `--control: #bcc5bf`
  - Ink tiers (AA+): `--ink: #111513`, `--muted: #47504b`, `--faint: #5c6660`
  - Primary Action: `--primary: #121614` / `--on-primary: #ffffff` (`--primary-hover` via `color-mix(in oklch, ...)`)
  - Brand (Nile Teal, ~195° OKLCH): `--brand: #076a6a` / `--on-brand: #ffffff`, `--brand-soft: #e0f3f3` / `--brand-ink: #044648`
  - Semantic Status (Leaf Green `--positive` ~148° OKLCH, ~46° hue separation from `--brand`): `--positive: #1b7334` (`--on-positive: #ffffff`, soft `#e2f5e8` / `#0e4720`), `--warning: #9a4a06` (soft `#fef4da` / `#663104`, border `#ecc66c`), `--negative: #b8202c` (`--on-negative: #ffffff`, soft `#fdebec` / `#7a141c`)
  - Charts & Categorical (`L=0.49` sRGB in-gamut, `--on-cat: #ffffff`, ≥5.97:1): `--chart-1: #076a6a`, `--chart-2: #47504b`, `--chart-3: #9a4a06`, `--chart-4: #2f659c`, `--cat-1..8`, `--cat-other: #58605c`
- **Dark Mode (`[data-theme="dark"]`, default):**
  - Ground: `#0b0d0c` | Surface: `#131615` | Raised: `#1b1f1d` | Elevated: `#232826` | Active: `#29302c`
  - Borders: `--border: #252b28`, `--rule: #1c211f`, `--control: #3b433f`
  - Ink tiers (OLED-safe AAA): `--ink: #e7ece9` (~15.2:1 on surface), `--muted: #a7b0aa`, `--faint: #87918b`
  - Primary Action: `--primary: #e7ece9` / `--on-primary: #0b0d0c` (`--primary-hover` via `color-mix(in oklch, ...)`)
  - Brand (Nile Teal, ~191° OKLCH): `--brand: #32d2cc` / `--on-brand: #041f20`, `--brand-soft: #0d2b2c` / `--brand-ink: #78e6e4`
  - Semantic Status (Leaf Green `--positive` ~149° OKLCH, ~42° hue separation from `--brand`): `--positive: #4cc96e` (`--on-positive: #06210f`, soft `#102a18` / `#82e49f`), `--warning: #e6ad3c` (soft `#2b2110` / `#f4cc74`, border `#5f4719`), `--negative: #f06c75` (`--on-negative: #1f0608`, soft `#2e1518` / `#f89aa0`)
  - Charts & Categorical (`L=0.74` sRGB in-gamut, `--on-cat: #0b0d0c`, ≥8.06:1): `--chart-1: #32d2cc`, `--chart-2: #9ba59f`, `--chart-3: #e6ad3c`, `--chart-4: #6ba2d8`, `--cat-1..8`, `--cat-other: #8c9590`

## 2. UI Component Stack (Aceternity → shadcn → Base UI)

- **Aceternity Layer (`web/src/components/aceternity/`):**
  - `SpotlightCard`: mouse-following radial Nile-Teal glow via DOM-ref CSS vars (zero React re-renders per `pointermove`, inert on touch/reduced motion).
  - `BorderBeam`: 1px animated hairline beam around focal containers (Home Hero status-toned, Quick Capture when focused/recording).
  - `AnimatedNumber`: spring-eased tabular counter on live balance updates (instant on mount and `prefers-reduced-motion`).
  - `SlidingPill` & `FadeSlideView`: `LazyMotion` (`domMax`, `strict`) shared-layout `layoutId` spring indicators for Sidebar, Bottom Dock, `UnderlineTabs`, and `Segmented`.
- **shadcn/ui + Base UI Layer (`web/src/components/ui/`):**
  - Configured via `web/components.json` (`style: "base-nova"`, Tailwind v4, `lucide-react` icons while preserving bespoke `BrandMark` SVG in `web/src/ui/Icons.tsx`).
  - Built on `@base-ui/react`: `Dialog` (`Sheet` & `CommandPalette`), `AlertDialog`, `Popover` (Floating UI collision avoidance for `HelpPopover`), `Tooltip`, `Select` (smart adapter in `web/src/ui/Primitives.tsx`), `Tabs`, `DropdownMenu`, `Switch`, `Progress`, and `Separator`.

## 3. Self-Hosted Typography, Type Floor & BiDi Rules

Strict `Content-Security-Policy` (`default-src 'self'`, `script-src 'self'`) prohibits third-party CDNs and inline `<script>` tags.
- **Anti-FOUC bootstrap:** External `web/public/boot.js` (`<script src="/boot.js"></script>` in `<head>`) synchronously applies saved `lang`, `dir`, `data-theme`, and `meta[name="theme-color"]` before first paint.
- **Primary UI & Arabic/English Text:** `IBM Plex Sans Arabic` (`arabic` + `latin` weights `400`, `500`, `600`, `700`; duplicate `ibm-plex-sans/latin-*` imports removed).
- **Tabular Figures, Codes & IDs:** `IBM Plex Mono` (`400`, `500`, `600`; `font-variant-numeric: tabular-nums lining-nums`).
- **12px Typography Floor:** All standard UI DOM text is `>= 12px` (`text-xs` minimum; compact `10–11px` labels allowed strictly inside dense React Flow canvas node badges).
- **Direction & BiDi Rules:**
  - Arabic defaults to `<html lang="ar" dir="rtl">`; English switches immediately to `<html lang="en" dir="ltr">`.
  - Hierarchical categories (`A › B`) and directional arrows (`→`, `↗`) flip cleanly in RTL via `inline-block rtl:rotate-180`.
  - Numeric values and ISO dates (`YYYY-MM-DD`) isolate cleanly with `<bdi dir="ltr">`.

## 4. Navigation, Layout Hierarchy & Accessibility Contracts

- **Desktop (`248px` sticky sidebar):** Brand header + primary full-width **`+ New Entry`** button + `⌘K` search pill; **Core** (`Home`, `Entries`, `Analytics`, `Planner`), **Organize** (`Categories`, `Investments`, `People`, `Chat`), and a hairline-separated **Footer Utility Strip** (`Inbox` with live badge, `Import`, super-admin `Traces`/`Admin`, `Settings`, user/sign-out, lang/theme toggles). Nav items trigger hover/focus chunk + API prefetch (`prefetchRoute`).
- **Mobile (`< 768px`):** Outer `pt-safe` header wrapping an inner `h-[52px]` bar (44×44px menu & search buttons, no duplicate top `+ New`) + 5-slot thumb-zone **Bottom Dock** (`Home`, `Entries`, elevated primary **`+`** pill, `Planner`, `More` drawer trigger with live inbox dot), all `>= 44px` tap targets.
- **Home Hero:** Single unmistakable focal point — eyebrow mode/pace badge, oversized tabular remaining EGP figure (`text-4xl sm:text-[42px]`), 8px semantic progress bar with inline spent/budget totals, and a 3-metric hairline footer strip (Daily safe pace, Days left / Runway, Liquid balance) aligned to logical start in both RTL and LTR.
- **Surfaces, Radii & Motion:** `12px` panels (`--radius-panel`), `8px` controls (`--radius-control`), subtle `--shadow-card` / `--shadow-float` elevation, hairline CSS-grid `DividedStrip` (`gap-px bg-rule`), snappy motion (`120ms` fast / `150ms` view fade & sheet entrance), and `.skeleton-shimmer` loading placeholders (with `prefers-reduced-motion` respected).
- **Overlays & ARIA:**
  - `HelpPopover`: `w-5 h-5` visible dot with `-inset-2.5` touch hit area, closes on `Escape` and outside `pointerdown`.
  - `Sheet`: portaled to `document.body`, locks `document.body.style.overflow`, traps `Tab`/`Shift+Tab` focus and restores focus on close, localized `aria-label={t.close}`.
  - No nested interactive controls inside `role="button"`; destructive confirmations use accessible inline controls (`bg-negative text-on-negative`), never `window.confirm()`.

## 5. Speed & Privacy Constraints

- **Zero disk persistence of financial data:** Client SWR cache (`web/src/api/cache.ts`) lives strictly in JS memory (`Map`), with generation-guarded `clearApiCache()` on 401 and sign-out.
- **Code-splitting budgets:** `react` (+ `clsx`) isolated from lazy `clerk`, `xyflow`, and `charts-vendor` chunks; Home renders a zero-dependency interactive SVG `HomeBurnChart` (~7.3 kB raw / 2.8 kB gz) with zero Recharts import; Service Worker `v4` uses cache-first for immutable `/assets/*`.
