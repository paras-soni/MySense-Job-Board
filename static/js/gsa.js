// GSA page: switch between "State + city" and "ZIP code" without reloading.
(function () {
  var form = document.querySelector("[data-gsa]");
  if (!form) return;
  var modeInput = document.getElementById("gsa-mode");
  var tabs = form.querySelectorAll("[data-mode]");
  function setMode(mode) {
    modeInput.value = mode;
    tabs.forEach(function (t) {
      var on = t.dataset.mode === mode;
      t.classList.toggle("on", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
    });
    form.querySelectorAll("[data-for]").forEach(function (box) {
      var on = box.dataset.for === mode;
      box.hidden = !on;
      box.querySelectorAll("input, select").forEach(function (el) {
        el.disabled = !on;
        el.required = on;
      });
    });
  }
  tabs.forEach(function (t) {
    t.addEventListener("click", function () { setMode(t.dataset.mode); });
  });
})();
