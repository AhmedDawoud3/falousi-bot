# DESIGN.md

Visual and interaction design contract for Falousi (`web/` + `web/public/login.css`), rebuilt from first principles around bilingual Arabic RTL / English LTR clarity, fast <5s mobile logging, and high-trust personal ledger arithmetic.

## 1. Visual Identity & Color Tokens

"Cairo Paper & Ink Ledger":
- **Achromatic chrome, deliberate data hue:** Navigation, containers, and primary actions use neutral stone/obsidian surfaces and high-contrast ink. Color is reserved for financial data series, pace status, and interactive focus rings.
- **Data Brand Accent (Nile Emerald):** `#0d6b62` (light) / `#48c9b8` (dark). Never purple/indigo gradients.
- **Light Mode (`[data-theme="light"]`):**
  - Ground: `#f6f6f4` (warm ledger paper)
  - Surface: `#ffffff` | Raised/well: `#f0f0ed` | Active nav pill: `#e7e7e3`
  - Borders: `--border: #e3e3de`, `--rule: #ededeb`, `--control: #c9c9c3`
  - Ink tiers (>= 4.5:1): `--ink: #111210`, `--muted: #525550`, `--faint: #666862`
  - Primary Action: `#141513` with `#ffffff` label
  - Semantic Status: `--positive: #157347` (soft `#e4f7ec` / `#093b23`), `--warning: #92400e` (`#fef6db` / `#682e08`), `--negative: #b91c1c` (`#feeceb` / `#7a1414`)
- **Dark Mode (`[data-theme="dark"]`, default):**
  - Ground: `#0a0b0a` (true neutral obsidian — zero navy/slate tint)
  - Surface: `#131413` | Raised/well: `#1c1e1c` | Active nav pill: `#242624`
  - Borders: `--border: #232523`, `--rule: #1a1c1a`, `--control: #3a3d3a`
  - Ink tiers (>= 4.5:1): `--ink: #f4f4f1`, `--muted: #b0b3ae`, `--faint: #8f938d`
  - Primary Action: `#f4f4f1` with `#0a0b0a` label
  - Semantic Status: `--positive: #3fc07a` (soft `#13291d` / `#6ee09f`), `--warning: #e5a93b` (`#2a2110` / `#f3c46b`), `--negative: #e85d68` (`#2c1618` / `#f58e96`)

## 2. Self-Hosted Typography & Numeric Precision

Strict `Content-Security-Policy` (`default-src 'self'`) prohibits third-party CDNs. Fonts are self-hosted inside the app bundle (`@fontsource/*`) and `web/public/fonts/`:
- **Primary UI & Arabic/English Text:** `IBM Plex Sans Arabic`, `IBM Plex Sans`, system sans fallback (weights `400`, `500`, `600`, `700`; bold `700` reserved primarily for headline monetary answers).
- **Tabular Figures, Codes & IDs:** `IBM Plex Mono` (`font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1`).
- **Direction & BiDi Rules:**
  - Arabic defaults to `<html lang="ar" dir="rtl">`; English switches immediately to `<html lang="en" dir="ltr">`.
  - All numeric columns are right-aligned (`text-align: right` in LTR / `dir="ltr"` isolated `tabular-nums` alignment inside cells), ISO dates (`YYYY-MM-DD`) wrapped in LRI/PDI isolates (`\u2066...\u2069`) or `dir="ltr"` spans.
  - Hierarchical categories (`A › B`) render part-by-part inside `<bdi>` nodes.

## 3. Spatial Architecture, Craft & Mobile Platform Layer

- **Open-Plane Workspace Shell:** 236px sticky sidebar on desktop (open plane over `--ground`, 1px structural rule, 3 logical navigation groups: Daily & Analysis, Wealth & Planning, Agent & System, plus quick utility triggers). On phone (`< 768px`), collapses into a clean 52px top bar + accessible slide drawer + bottom dock strip for fast one-handed access without obscuring page content.
- **Tight Bimodal Radii:** `8px` panels (`--radius-panel`), `6px` inputs & buttons (`--radius-control`), full pills (`999px`) only for compact status chips and segmented thumbs. Zero drop-shadow noise on flat bordered cards; subtle shadows restricted strictly to floating menus, sheets, and dialogs.
- **Author-Grade Iconography:** Unified `1.5px` stroke inline SVG set (`Icons.jsx`), never emojis or decorative tinted boxes on KPI tiles.
- **Mobile-Native Mechanics:**
  - `viewport-fit=cover` and `interactive-widget=resizes-content` + dynamic `theme-color` meta sync.
  - `100dvh` workspace shell height, `overscroll-behavior: none` root and `contain` inside sheets/drawers.
  - `16px` input font minimum on touch (`@media (pointer: coarse)`) to prevent iOS Safari focus auto-zoom.
  - `@media (hover: hover) and (pointer: fine)` wrapping hover styles, instant `:active` press tactile response (`120ms cubic-bezier(0.22, 1, 0.36, 1)`), and `-webkit-tap-highlight-color: transparent`.

## 4. Data Integrity & Security Constraints

- **Direct Backend Schema Fidelity:** UI components consume real backend JSON responses directly (with zero translation adapters).
- **Plaintext Rendering & Trace Isolation:** User notes, AI responses, receipts, and inbound emails always render as escaped text (no unsafe HTML injection). Agent traces never call `/api/translate`.
- **Reversible Mutations & Capture Speed:** Quick Capture accepts typed text, 16 kHz mono WAV voice notes, and clipboard/file receipt screenshots from every core workflow, surfacing pending confirmations inline.
