(() => {
  try {
    const root = document.documentElement;
    const savedLang = localStorage.getItem("falousi.lang");
    const lang = savedLang === "en" ? "en" : "ar";
    root.lang = lang;
    root.dir = lang === "en" ? "ltr" : "rtl";

    const savedTheme = localStorage.getItem("falousi.theme");
    const theme = savedTheme === "light" || savedTheme === "system" ? savedTheme : "dark";
    let effective = theme;
    if (theme === "system") {
      effective =
        window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    }
    root.dataset.theme = effective;

    const color = effective === "dark" ? "#0b0d0c" : "#f3f5f3";
    const metas = document.querySelectorAll('meta[name="theme-color"]');
    for (const meta of metas) {
      meta.setAttribute("content", color);
    }
  } catch {}
})();
