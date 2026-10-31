const token = (name) => `var(--${name})`;

export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        bg: token("bg"),
        panel: token("panel"),
        ink: token("ink"),
        muted: token("muted"),
        line: token("line"),
        brand: token("brand"),
        "brand-soft": token("brand-soft"),
        "on-brand": token("on-brand"),
        wait: token("wait"),
        "wait-soft": token("wait-soft"),
        stop: token("stop"),
        "stop-soft": token("stop-soft"),
      },
      fontFamily: {
        sans: ['"Segoe UI"', '"Noto Sans Arabic"', '"SF Arabic"', "system-ui", "sans-serif"],
      },
    },
  },
};
