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

// Drag to reorder: grab the handle with a mouse or finger, or focus it and press the up or down arrow.
(function () {
  document.querySelectorAll("[data-sortable]").forEach(function (list) {
    var url = list.dataset.reorderUrl;
    var csrf = document.querySelector("#confirm-form [name=csrfmiddlewaretoken], [name=csrfmiddlewaretoken]");
    var before;
    function ids() {
      return Array.prototype.map.call(list.querySelectorAll(":scope > [data-id]"), function (r) { return r.dataset.id; });
    }
    function save() {
      var now = ids();
      if (!url || now.join() === before.join()) return;
      var body = new URLSearchParams();
      now.forEach(function (id) { body.append("order", id); });
      fetch(url, { method: "POST", body: body, headers: { "X-CSRFToken": csrf ? csrf.value : "" } })
        .then(function (r) { if (!r.ok) location.reload(); })
        .catch(function () { location.reload(); });
    }
    list.addEventListener("pointerdown", function (e) {
      var handle = e.target.closest("[data-handle]");
      var row = handle && handle.closest("[data-row]");
      if (!row || (e.button !== undefined && e.button !== 0)) return;
      e.preventDefault();
      before = ids();
      row.classList.add("dragging");
      document.body.classList.add("dragging-list");
      // Listen on the document: moving the row in the page would drop a capture on the handle.
      function move(ev) {
        var rows = Array.prototype.filter.call(list.children, function (c) { return c !== row && c.hasAttribute("data-row"); });
        var target = null;
        for (var i = 0; i < rows.length; i++) {
          var box = rows[i].getBoundingClientRect();
          if (ev.clientY < box.top + box.height / 2) { target = rows[i]; break; }
        }
        if (target !== row.nextElementSibling) list.insertBefore(row, target);
      }
      function done() {
        document.removeEventListener("pointermove", move);
        document.removeEventListener("pointerup", done);
        document.removeEventListener("pointercancel", done);
        row.classList.remove("dragging");
        document.body.classList.remove("dragging-list");
        save();
      }
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", done);
      document.addEventListener("pointercancel", done);
    });
    list.addEventListener("keydown", function (e) {
      var handle = e.target.closest("[data-handle]");
      if (!handle || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
      var row = handle.closest("[data-row]");
      before = ids();
      e.preventDefault();
      if (e.key === "ArrowUp" && row.previousElementSibling) list.insertBefore(row, row.previousElementSibling);
      if (e.key === "ArrowDown" && row.nextElementSibling) list.insertBefore(row.nextElementSibling, row);
      handle.focus();
      save();
    });
  });
})();

// State filter: pick one or more states. Suggestions start with the two-letter code
// ("co" gives "CO - Colorado"); each pick becomes a removable tag.
(function () {
  var box = document.querySelector("[data-state-box]");
  var data = document.getElementById("us-states");
  if (!box || !data) return;
  var states = JSON.parse(data.textContent);
  var tagbox = box.querySelector("[data-tagbox]");
  var input = tagbox.querySelector("input");
  var hidden = box.querySelector("input[type=hidden]");
  var list = box.querySelector("ul");
  var shown = [], active = -1;

  function values() {
    return Array.prototype.map.call(tagbox.querySelectorAll(".tag"), function (t) { return t.dataset.value; });
  }
  function sync() {
    hidden.value = values().join(", ");
    input.placeholder = values().length ? "Add another" : "e.g. CO, Texas";
  }
  function addTag(value) {
    value = value.trim();
    if (!value || values().some(function (v) { return v.toLowerCase() === value.toLowerCase(); })) return;
    var tag = document.createElement("span");
    tag.className = "tag";
    tag.dataset.value = value;
    tag.appendChild(document.createTextNode(value));
    var x = document.createElement("button");
    x.type = "button";
    x.setAttribute("aria-label", "Remove " + value);
    x.textContent = "×";
    tag.appendChild(x);
    tagbox.insertBefore(tag, input);
    sync();
  }
  tagbox.addEventListener("click", function (e) {
    var x = e.target.closest(".tag button");
    if (x) { x.parentNode.remove(); sync(); input.focus(); }
    else if (e.target === tagbox) input.focus();
  });
  // Every spelling of a state: used so "colorado" or "co" becomes "CO - Colorado".
  function toState(text) {
    var t = text.trim().toLowerCase();
    for (var i = 0; i < states.length; i++) {
      var s = states[i];
      if (t === s.abbr.toLowerCase() || t === s.name.toLowerCase() || t === (s.abbr + " - " + s.name).toLowerCase()) return s.abbr + " - " + s.name;
    }
    return text.trim();
  }
  function matches(text) {
    var t = text.trim().toLowerCase();
    if (!t) return [];
    var taken = values().map(function (v) { return v.toLowerCase(); });
    var byCode = [], byName = [], inside = [];
    states.forEach(function (s) {
      if (taken.indexOf((s.abbr + " - " + s.name).toLowerCase()) >= 0) return;
      var code = s.abbr.toLowerCase(), name = s.name.toLowerCase();
      if (code.indexOf(t) === 0) byCode.push(s);
      else if (name.indexOf(t) === 0) byName.push(s);
      else if (t.length > 2 && name.indexOf(t) > 0) inside.push(s);
    });
    return byCode.concat(byName, inside);
  }
  function close() { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; }
  function highlight(i) {
    Array.prototype.forEach.call(list.children, function (li, n) {
      li.setAttribute("aria-selected", n === i ? "true" : "false");
      if (n === i) li.scrollIntoView({ block: "nearest" });
    });
    active = i;
  }
  function choose(s) { addTag(s.abbr + " - " + s.name); input.value = ""; close(); }
  function open() {
    shown = matches(input.value);
    list.textContent = "";
    if (!shown.length) return close();
    shown.forEach(function (s) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      var code = document.createElement("b");
      code.textContent = s.abbr;
      li.appendChild(code);
      li.appendChild(document.createTextNode(" - " + s.name));
      li.addEventListener("mousedown", function (e) { e.preventDefault(); choose(s); });
      list.appendChild(li);
    });
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    highlight(0);
  }
  function commitTyped() {
    input.value.split(",").forEach(function (part) { if (part.trim()) addTag(toState(part)); });
    input.value = "";
  }
  input.addEventListener("input", function () {
    if (input.value.indexOf(",") >= 0) { commitTyped(); close(); return; }
    open();
  });
  input.addEventListener("blur", close);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Backspace" && !input.value) {
      var tags = tagbox.querySelectorAll(".tag");
      if (tags.length) { tags[tags.length - 1].remove(); sync(); }
      return;
    }
    if (list.hidden) { if (e.key === "ArrowDown") open(); return; }
    if (e.key === "ArrowDown") { e.preventDefault(); highlight(Math.min(active + 1, shown.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); highlight(Math.max(active - 1, 0)); }
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); choose(shown[active]); }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Tab" && active >= 0) { choose(shown[active]); }
  });
  // Text left in the box when the form is sent still counts.
  var form = input.form;
  if (form) form.addEventListener("submit", function () { commitTyped(); });
})();

// Clients search: the dropdown (State / Client) decides what the box suggests.
(function () {
  var form = document.querySelector("[data-clients-search]");
  if (!form) return;
  var states = JSON.parse(document.getElementById("us-states").textContent);
  var clients = JSON.parse(document.getElementById("client-names").textContent);
  var by = form.querySelector("#clients-by");
  var input = form.querySelector("#clients-q");
  var label = form.querySelector("#clients-q-label");
  var list = form.querySelector("#clients-list");
  var shown = [], active = -1;

  function stateMatches(t) {
    var byCode = [], byName = [], inside = [];
    states.forEach(function (s) {
      var code = s.abbr.toLowerCase(), name = s.name.toLowerCase();
      var item = { text: s.abbr + " - " + s.name, bold: s.abbr, rest: " - " + s.name };
      if (code.indexOf(t) === 0) byCode.push(item);
      else if (name.indexOf(t) === 0) byName.push(item);
      else if (t.length > 2 && name.indexOf(t) > 0) inside.push(item);
    });
    return byCode.concat(byName, inside);
  }
  function simple(x) { return x.toLowerCase().replace(/[^a-z0-9]/g, ""); }
  function clientMatches(t) {
    var s = simple(t), starts = [], inside = [];
    clients.forEach(function (c) {
      var names = [c.name].concat(c.aliases || []).map(simple);
      var item = { text: c.name, bold: "", rest: c.name };
      if (names.some(function (n) { return n.indexOf(s) === 0; })) starts.push(item);
      else if (names.some(function (n) { return n.indexOf(s) > 0; })) inside.push(item);
    });
    return starts.concat(inside);
  }
  function matches() {
    var t = input.value.trim().toLowerCase();
    if (!t) return [];
    return by.value === "state" ? stateMatches(t) : clientMatches(t);
  }
  function close() { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; }
  function highlight(i) {
    Array.prototype.forEach.call(list.children, function (li, n) {
      li.setAttribute("aria-selected", n === i ? "true" : "false");
      if (n === i) li.scrollIntoView({ block: "nearest" });
    });
    active = i;
  }
  function choose(item) { input.value = item.text; close(); }
  function open() {
    shown = matches();
    list.textContent = "";
    if (!shown.length) return close();
    shown.forEach(function (item) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      if (item.bold) {
        var b = document.createElement("b");
        b.textContent = item.bold;
        li.appendChild(b);
      }
      li.appendChild(document.createTextNode(item.rest));
      li.addEventListener("mousedown", function (e) { e.preventDefault(); choose(item); });
      list.appendChild(li);
    });
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    highlight(0);
  }
  by.addEventListener("change", function () {
    var isState = by.value === "state";
    label.textContent = isState ? "State name or code" : "Client name";
    input.placeholder = isState ? "e.g. CO or Colorado" : "e.g. Aya";
    input.value = "";
    close();
    input.focus();
  });
  input.addEventListener("input", open);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", function (e) {
    if (list.hidden) { if (e.key === "ArrowDown") open(); return; }
    if (e.key === "ArrowDown") { e.preventDefault(); highlight(Math.min(active + 1, shown.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); highlight(Math.max(active - 1, 0)); }
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); choose(shown[active]); }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Tab" && active >= 0) { choose(shown[active]); }
  });
})();
