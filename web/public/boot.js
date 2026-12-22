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
      delete root.dataset.theme;
      effective =
        window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    } else {
      root.dataset.theme = theme;
    }

    const color = effective === "dark" ? "#0b0d0c" : "#f5f5f2";
    const metas = document.querySelectorAll('meta[name="theme-color"]');
    for (const meta of metas) {
      meta.setAttribute("content", color);
    }
  } catch {}
})();
