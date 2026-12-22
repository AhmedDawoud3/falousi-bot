/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx,ts,tsx}"],
  future: {
    hoverOnlyWhenSupported: true,
  },
  theme: {
    extend: {
      colors: {
        ground: "var(--ground)",
        surface: "var(--surface)",
        raised: "var(--raised)",
        elevated: "var(--elevated)",
        active: "var(--active)",
        border: "var(--border)",
        rule: "var(--rule)",
        control: "var(--control)",
        ink: "var(--ink)",
        muted: "var(--muted)",
        faint: "var(--faint)",
        primary: "var(--primary)",
        "on-primary": "var(--on-primary)",
        brand: "var(--brand)",
        "on-brand": "var(--on-brand)",
        "brand-soft": "var(--brand-soft)",
        "brand-ink": "var(--brand-ink)",
        positive: "var(--positive)",
        "on-positive": "var(--on-positive)",
        "positive-soft": "var(--positive-soft)",
        "positive-ink": "var(--positive-ink)",
        warning: "var(--warning)",
        "warning-soft": "var(--warning-soft)",
        "warning-ink": "var(--warning-ink)",
        "warning-border": "var(--warning-border)",
        negative: "var(--negative)",
        "on-negative": "var(--on-negative)",
        "negative-soft": "var(--negative-soft)",
        "negative-ink": "var(--negative-ink)",
      },
      fontFamily: {
        sans: ['"IBM Plex Sans Arabic"', '"IBM Plex Sans"', "system-ui", "-apple-system", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      borderRadius: {
        panel: "var(--radius-panel)",
        control: "var(--radius-control)",
      },
      boxShadow: {
        card: "var(--shadow-card)",
      },
    },
  },
  plugins: [],
};
