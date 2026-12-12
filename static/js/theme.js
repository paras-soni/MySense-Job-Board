// Applied before the first paint, so there is no flash of the wrong theme.
(function () {
  var theme, sidebar;
  try { theme = localStorage.getItem("theme"); sidebar = localStorage.getItem("mysense-sidebar"); } catch (e) {}
  if (theme !== "light" && theme !== "dark") theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.sidebar = sidebar || "open";
})();
