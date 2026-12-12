// MySense UI helpers. Loaded with "defer"; every block is optional per page.
(function () {
  var root = document.documentElement;
  function save(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }

  // Light / dark. Same "theme" key as the Django admin, so both stay in step.
  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    var label = function () {
      var text = root.dataset.theme === "dark" ? "Light mode" : "Dark mode";
      themeBtn.querySelector(".label").textContent = text;
      themeBtn.title = text;
    };
    themeBtn.addEventListener("click", function () {
      root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
      save("theme", root.dataset.theme);
      label();
    });
    label();
  }

  var collapseBtn = document.getElementById("sidebar-toggle");
  if (collapseBtn) {
    collapseBtn.setAttribute("aria-pressed", root.dataset.sidebar === "collapsed");
    collapseBtn.addEventListener("click", function () {
      var collapsed = root.dataset.sidebar !== "collapsed";
      root.dataset.sidebar = collapsed ? "collapsed" : "open";
      collapseBtn.setAttribute("aria-pressed", collapsed);
      save("mysense-sidebar", root.dataset.sidebar);
    });
  }

  // Toasts: success messages fade after 6 s, errors stay until closed.
  document.querySelectorAll(".toast").forEach(function (toast) {
    toast.querySelector("button").addEventListener("click", function () { toast.remove(); });
    if (!toast.classList.contains("error")) setTimeout(function () { toast.remove(); }, 6000);
  });

  var show = document.getElementById("show-password");
  if (show) {
    show.addEventListener("click", function () {
      var input = document.getElementById("password");
      var hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      show.textContent = hidden ? "Hide" : "Show";
    });
  }

  // Drag-and-drop file picker.
  var zone = document.querySelector(".dropzone");
  if (zone) {
    var input = zone.querySelector("input[type=file]");
    var name = zone.querySelector(".filename");
    var showName = function () { name.textContent = input.files.length ? input.files[0].name : ""; };
    input.addEventListener("change", showName);
    ["dragenter", "dragover"].forEach(function (type) {
      zone.addEventListener(type, function (e) { e.preventDefault(); zone.classList.add("drag"); });
    });
    ["dragleave", "drop"].forEach(function (type) {
      zone.addEventListener(type, function (e) { e.preventDefault(); zone.classList.remove("drag"); });
    });
    zone.addEventListener("drop", function (e) {
      if (!e.dataTransfer.files.length) return;
      var dt = new DataTransfer();
      dt.items.add(e.dataTransfer.files[0]);
      input.files = dt.files;
      showName();
    });
    // A file dropped just outside the box must not make the browser leave the page.
    ["dragover", "drop"].forEach(function (type) {
      window.addEventListener(type, function (e) { e.preventDefault(); });
    });
    zone.closest("form").addEventListener("submit", function () {
      var btn = this.querySelector("button[type=submit]");
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner" aria-hidden="true"></span> Reading file…';
    });
    window.addEventListener("pageshow", function (e) { if (e.persisted) location.reload(); });
  }

  // Dropdowns close on outside click or Escape; only one is open at a time.
  var dropdowns = document.querySelectorAll("details.dropdown");
  function closeOthers(keep) {
    dropdowns.forEach(function (d) { if (d !== keep) d.open = false; });
  }
  document.addEventListener("click", function (e) { closeOthers(e.target.closest("details.dropdown")); });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    dropdowns.forEach(function (d) {
      if (d.open) { d.open = false; d.querySelector("summary").focus(); }
    });
  });

  // Portal form: ordered column mappings.
  var box = document.querySelector("[data-mappings]");
  if (box) {
    var list = box.querySelector("[data-rows]");
    var template = box.querySelector("[data-row-template]");
    var options = JSON.parse(document.getElementById("mapping-options").textContent);
    var refresh = function () {
      box.querySelector("[data-empty]").hidden = list.children.length > 0;
    };
    box.querySelector("[data-add-all]").addEventListener("click", function () {
      var have = Array.prototype.map.call(list.querySelectorAll("[name=map_field]"), function (i) { return i.value; });
      options.forEach(function (option) {
        if (have.indexOf(option.key) >= 0) return;
        var row = template.content.firstElementChild.cloneNode(true);
        row.querySelector(".name").textContent = option.label;
        row.querySelector("[name=map_field]").value = option.key;
        var header = row.querySelector("[name=map_header]");
        header.value = option.label;
        header.setAttribute("aria-label", "Sheet column heading for " + option.label);
        list.appendChild(row);
      });
      refresh();
    });
    box.querySelector("[data-clear]").addEventListener("click", function () {
      list.textContent = "";
      refresh();
    });
    list.addEventListener("click", function (e) {
      var button = e.target.closest("button");
      if (!button) return;
      var row = button.closest("[data-row]");
      if (button.hasAttribute("data-remove")) row.remove();
      if (button.hasAttribute("data-up") && row.previousElementSibling) list.insertBefore(row, row.previousElementSibling);
      if (button.hasAttribute("data-down") && row.nextElementSibling) list.insertBefore(row.nextElementSibling, row);
      if (button.isConnected) button.focus();
      refresh();
    });
  }

  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });
})();

// "Upload busy" pop-up.
(function () {
  var busy = document.getElementById("busy-dialog");
  if (busy) busy.showModal();
  document.querySelectorAll("[data-close]").forEach(function (button) {
    button.addEventListener("click", function () {
      button.closest("dialog").close();
      if (button.hasAttribute("data-pick-file")) document.querySelector("input[type=file]").click();
    });
  });
  document.querySelectorAll("[data-once]").forEach(function (button) {
    button.addEventListener("click", function () { setTimeout(function () { button.disabled = true; }); });
  });
})();

// When the session times out, an open page goes to the login screen by itself.
(function () {
  var app = document.querySelector("[data-session-check]");
  if (!app) return;
  setInterval(function () {
    fetch(app.dataset.sessionCheck, { cache: "no-store" }).then(function (r) {
      if (r.status === 401) location.reload();
    }).catch(function () {});
  }, 60000);
})();

// Delete confirmation pop-up.
(function () {
  var dlg = document.getElementById("confirm-dialog");
  if (!dlg) return;
  var form = document.getElementById("confirm-form");
  var msg = document.getElementById("confirm-message");
  var wrap = document.getElementById("typed-wrap");
  var typed = document.getElementById("confirm-text");
  var ok = document.getElementById("confirm-ok");
  var needsTyping = false;

  document.querySelectorAll("[data-confirm-url]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      form.action = btn.dataset.confirmUrl;
      msg.textContent = btn.dataset.confirmMessage;
      needsTyping = btn.dataset.confirmTyped === "1";
      wrap.hidden = !needsTyping;
      typed.value = "";
      ok.disabled = needsTyping;
      ok.className = "btn" + (btn.dataset.confirmDanger === "1" ? " danger" : "");
      ok.textContent = btn.dataset.confirmLabel || "Confirm";
      dlg.showModal();
      if (needsTyping) typed.focus();
    });
  });
  typed.addEventListener("input", function () {
    ok.disabled = needsTyping && typed.value.trim() !== "DELETE";
  });
  document.getElementById("confirm-cancel").addEventListener("click", function () { dlg.close(); });
  // Prevent double submission.
  form.addEventListener("submit", function () { ok.disabled = true; });
})();
