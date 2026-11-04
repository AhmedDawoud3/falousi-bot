# DESIGN.md — Falousi Web Ledger (`فلوسي`)

## 1. Visual Direction & Own-World
- **Archetype:** Crisp Achromatic Ledger (`achromatic-ledger`) framed inside a Precision Sheet Workspace (`framed-sheet`).
- **Direction Seed:** `seed:88c0d6ea8df67b66` (`split_40_60` / `ledger` / `comparison_strip`), taste seed `717788942`.
- **Use Scene:** A single-owner bilingual (Egyptian Arabic RTL & English LTR) personal finance, budget pace, and Thndr portfolio workspace used both one-handed on mobile in Cairo and at a desktop wealth desk.
- **Core Discipline:**
  - Resting surfaces carry **zero decorative drop shadows**; hierarchy comes from surface luminance (`--ground` vs `--surface` vs `--raised`) and `1px solid` hairline borders (`--border`, `--rule`).
  - **Single Functional Accent:** EGP Emerald (`#0d6b62` in light mode, `#5fcabc` in dark mode) is reserved exclusively for the primary data series, the free-to-spend pace gauge, and positive delta indicators. Primary buttons and active chrome remain monochrome (`--primary` / `--on-primary`).
  - **Strict Tabular Numerals:** All currency amounts, dates, percentages, and shares use `font-variant-numeric: tabular-nums` (`.num`) and render in `dir="ltr"` with explicit EGP (`ج.م` / `EGP`) units.

## 2. Color Tokens (Light & Dark)

| Token | Light Paper (`:root`, `[data-theme="light"]`) | Dark Ledger (`[data-theme="dark"]`, `prefers-color-scheme: dark`) | Purpose |
| :--- | :--- | :--- | :--- |
| `--ground` | `#f6f7f6` | `#0a0c0b` | Outer app shell & sidebar background |
| `--surface` | `#ffffff` | `#111413` | Framed sheet canvas & primary panels |
| `--raised` | `#f8f9f8` | `#161a18` | Inputs, sub-strips, table headers |
| `--active` | `#eff2f0` | `#1e2421` | Active nav & selected command item |
| `--border` | `#e6e8e6` | `#202523` | `1px` panel and sheet borders |
| `--rule` | `#eff1ef` | `#191d1b` | Internal row and cell hairlines |
| `--control` | `#cfd5d2` | `#2d3431` | Input and secondary button borders |
| `--ink` | `#0f1311` | `#f1f4f2` | Primary text and headline figures |
| `--muted` | `#525956` | `#9aa39f` | Secondary labels and table headers |
| `--faint` | `#848c88` | `#616a66` | Hints, timestamps, and disabled copy |
| `--primary` | `#111513` | `#f1f4f2` | Primary action fill |
| `--on-primary` | `#fafafa` | `#0a0c0b` | Primary action text |
| `--brand` | `#0d6b62` | `#5fcabc` | EGP Emerald data & pace accent |
| `--wait` | `#a85507` | `#e09f3e` | Pace warning & pending confirmation |
| `--stop` | `#c53030` | `#e26d6d` | Over-budget, negative P&L, delete |

## 3. Adaptive App Shell (`Mobile < 768px` vs `Desktop >= 768px`)
- **Desktop (`>= 768px`):**
  - `232px` grouped sidebar (`Daily`: Home, Entries, Charts; `Wealth`: Planner, Investments, People; `System`: Agent Inbox with live open-proposal badge, Settings) + inset framed sheet (`max-w-[1240px]`).
  - Pinned Quick-Capture bar at the top of the sheet (`/` to focus, `⌘K` for the `cmdk` Command Menu).
- **Mobile (`< 768px`):**
  - Compact `48px` sticky header (`pt-safe`) with quick language and theme toggles.
  - Persistent thumb-zone Quick-Capture dock (text/ask input, 16 kHz WAV voice recording with live timer, receipt camera upload, and `+` Detailed Entry sheet) docked directly above a 5-slot bottom bar (`Home`, `Entries`, `Charts`, `Planner`, and `More` sheet for `Investments`, `People`, `Inbox`, `Settings`).

## 4. Typography, Motion & Native Feel
- **Font Stack:** `"IBM Plex Sans Arabic", "Inter", system-ui` for UI and bilingual copy; tabular numerals via `.num` (`font-variant-numeric: tabular-nums`).
- **Live Number Transitions:** `@number-flow/react` on headline figures (Free-to-Spend remaining, Net Worth, Portfolio Value, and Monthly Split unassigned balance).
- **Easing & Touch:**
  - `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)` (`120ms` `scale(0.97)` `:active` feedback on all `.pressable` controls).
  - `--ease-drawer: cubic-bezier(0.32, 0.72, 0, 1)` on `motion` bottom sheets and dialogs.
  - Coarse-pointer inputs lock to `16px` (`@media (pointer: coarse)`) to prevent iOS Safari focus zoom; `interactive-widget=resizes-content` keeps bottom docks aligned above the virtual keyboard.

## 5. Asset Provenance
- All icons are authored inline stroke SVGs (`1.65px` stroke, `web/src/ui.jsx`); zero external rasters or third-party image files are shipped.
