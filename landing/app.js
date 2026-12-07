(function () {
  "use strict";
  var C = window.APP_CONFIG || {};
  var B = window.BARRIOS;
  var qs = new URLSearchParams(location.search);
  var code = (qs.get("c") || "").trim().toLowerCase();
  var tag = (qs.get("t") || "").trim().slice(0, 40);
  var profile = null;
  var pollTimer = null;
  var $ = function (id) { return document.getElementById(id); };

  var VIEWS = ["loading", "waitlist", "waitlist-done", "invalid", "setup", "telegram", "done"];
  function show(name) {
    VIEWS.forEach(function (v) { $("view-" + v).hidden = v !== name; });
    window.scrollTo(0, 0);
  }

  function headers() {
    var h = { "Content-Type": "application/json", apikey: C.SUPABASE_ANON_KEY };
    // Las claves nuevas (sb_publishable_...) viajan solo en apikey; las viejas (JWT) tambien en Authorization.
    if (!/^sb_/.test(C.SUPABASE_ANON_KEY || "")) h.Authorization = "Bearer " + C.SUPABASE_ANON_KEY;
    return h;
  }

  function rpc(name, args) {
    return fetch(new URL(C.SUPABASE_URL.trim()).origin + "/rest/v1/rpc/" + name, {
      method: "POST", headers: headers(), body: JSON.stringify(args || {})
    }).then(function (r) {
      return r.text().then(function (t) {
        var data = t ? JSON.parse(t) : null;
        if (!r.ok) { var e = new Error((data && data.message) || ("http_" + r.status)); throw e; }
        return data;
      });
    });
  }

  function track(event) {
    rpc("track_event", { p_tag: tag || (profile && profile.source_tag) || null, p_event: event }).catch(function () {});
  }

  function errText(e) {
    var m = (e && e.message) || "";
    if (m === "consent_required") return "Tenés que aceptar el uso de tus datos para seguir.";
    if (m === "invalid_email") return "Revisá el email, parece que está mal escrito.";
    if (m === "invalid_name") return "Escribí tu nombre.";
    if (m === "invalid_code") return "Este link ya no es válido.";
    return "No pude guardar. Probá de nuevo en un minuto.";
  }

  function showErr(id, text) { var el = $(id); el.textContent = text; el.hidden = false; el.scrollIntoView({ block: "nearest" }); }

  // ---------- Lista de espera ----------
  function initWaitlist() {
    show("waitlist");
    $("waitlist-form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      $("waitlist-error").hidden = true;
      var btn = $("w-submit"); btn.disabled = true;
      rpc("join_waitlist", {
        p_name: $("w-name").value, p_email: $("w-email").value.trim(),
        p_looking_for: $("w-looking").value, p_tag: tag || null, p_consent: $("w-consent").checked,
        p_newsletter: $("w-news").checked
      }).then(function () { track("waitlist_join"); show("waitlist-done"); })
        .catch(function (e) { showErr("waitlist-error", errText(e)); btn.disabled = false; });
    });
  }

  // ---------- Filtros ----------
  var selected = { barrios: {}, districts: {} };

  function buildZones() {
    var presets = $("presets");
    B.presets.forEach(function (p) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.textContent = p.label; b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", function () {
        var on = b.getAttribute("aria-pressed") !== "true";
        p.barrios.forEach(function (n) { selected.barrios[n] = on; });
        refreshZones();
      });
      b._preset = p;
      presets.appendChild(b);
    });
    var wrap = $("districts");
    B.districts.forEach(function (d, i) {
      var det = document.createElement("details"); det.className = "district"; det.dataset.district = d.name;
      var sum = document.createElement("summary");
      sum.innerHTML = "<span></span><span class='count'></span>";
      sum.firstChild.textContent = d.name;
      det.appendChild(sum);
      var box = document.createElement("div"); box.className = "barrios";
      var all = document.createElement("label"); all.className = "check";
      all.innerHTML = "<input type='checkbox'><span><b>Todo el distrito</b></span>";
      all.firstChild.addEventListener("change", function (ev) { selected.districts[d.name] = ev.target.checked; refreshZones(); });
      all.firstChild.dataset.all = d.name;
      box.appendChild(all);
      d.barrios.forEach(function (n) {
        var l = document.createElement("label"); l.className = "check";
        var cb = document.createElement("input"); cb.type = "checkbox"; cb.dataset.barrio = n;
        cb.addEventListener("change", function () { selected.barrios[n] = cb.checked; refreshZones(); });
        var s = document.createElement("span"); s.textContent = n;
        l.appendChild(cb); l.appendChild(s); box.appendChild(l);
      });
      det.appendChild(box); wrap.appendChild(det);
    });
    wireZoneSearch();
  }

  function norm(t) {
    return String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();
  }

  // Buscador: filtra los barrios de todos los distritos y abre los que tienen coincidencias.
  function wireZoneSearch() {
    var input = $("zone-search");
    if (!input) return;
    input.addEventListener("input", function () {
      var q = norm(input.value), any = false;
      document.querySelectorAll("details.district").forEach(function (det) {
        var hits = 0;
        det.querySelectorAll("[data-barrio]").forEach(function (cb) {
          var label = cb.closest("label");
          var match = !q || norm(cb.dataset.barrio).indexOf(q) >= 0;
          label.hidden = !match;
          if (match) hits++;
        });
        var all = det.querySelector("[data-all]");
        if (all) all.closest("label").hidden = !!q;
        var nameMatch = q && norm(det.dataset.district).indexOf(q) >= 0;
        if (nameMatch) det.querySelectorAll("[data-barrio]").forEach(function (cb) { cb.closest("label").hidden = false; });
        var show = !q || hits > 0 || nameMatch;
        det.hidden = !show;
        det.open = !!q && show;
        if (show) any = true;
      });
      $("zone-empty").hidden = any || !q;
    });
  }

  function refreshZones() {
    document.querySelectorAll("[data-barrio]").forEach(function (cb) {
      var all = !!selected.districts[cb.closest("details").dataset.district];
      cb.checked = all || !!selected.barrios[cb.dataset.barrio];   // con el distrito entero, sus barrios van tildados
      cb.disabled = all;
    });
    document.querySelectorAll("[data-all]").forEach(function (cb) { cb.checked = !!selected.districts[cb.dataset.all]; });
    document.querySelectorAll("details.district").forEach(function (det) {
      var d = det.dataset.district, n = 0;
      if (selected.districts[d]) n = "todo";
      else det.querySelectorAll("[data-barrio]").forEach(function (cb) { if (cb.checked) n++; });
      det.querySelector(".count").textContent = n === "todo" ? "todo el distrito" : (n ? n + " elegido" + (n > 1 ? "s" : "") : "");
    });
    document.querySelectorAll("#presets .chip").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b._preset.barrios.every(function (n) { return selected.barrios[n]; })));
    });
  }

  function numOrNull(id) {
    var v = $(id).value.trim();
    if (v === "") return null;
    var n = Number(v);
    return isFinite(n) && n >= 0 ? n : null;
  }

  function readFilters() {
    var districts = Object.keys(selected.districts).filter(function (d) { return selected.districts[d]; });
    var barrios = Object.keys(selected.barrios).filter(function (n) {
      if (!selected.barrios[n]) return false;
      // si ya eligio el distrito entero, el barrio suelto sobra
      var dist = B.districts.filter(function (d) { return d.barrios.indexOf(n) >= 0; })[0];
      return !(dist && selected.districts[dist.name]);
    });
    return {
      districts: districts, barrios: barrios,
      max_price: numOrNull("f-max"), min_price: numOrNull("f-min"),
      min_m2: numOrNull("f-m2"), min_beds: numOrNull("f-beds"),
      has_pets: $("f-pets").checked, price_drops: $("f-drops").checked
    };
  }

  function fillForm(f) {
    f = f || {};
    selected = { barrios: {}, districts: {} };
    (f.districts || []).forEach(function (d) { selected.districts[d] = true; });
    (f.barrios || []).forEach(function (n) { selected.barrios[n] = true; });
    $("f-max").value = f.max_price != null ? f.max_price : "";
    $("f-min").value = f.min_price != null ? f.min_price : "";
    $("f-m2").value = f.min_m2 != null ? f.min_m2 : "";
    $("f-beds").value = f.min_beds != null ? f.min_beds : "";
    $("f-pets").checked = !!f.has_pets;
    $("f-drops").checked = f.price_drops !== false;
    refreshZones();
  }

  function euro(n) { return Number(n).toLocaleString("es-ES") + " €"; }

  function summaryRows(f) {
    var zonas = [].concat(f.districts || [], f.barrios || []);
    var rows = [
      ["Zonas", zonas.length ? zonas.join(", ") : "Toda Barcelona"],
      ["Precio", f.max_price != null || f.min_price != null
        ? (f.min_price != null ? "desde " + euro(f.min_price) + " " : "") + (f.max_price != null ? "hasta " + euro(f.max_price) : "")
        : "Sin límite"],
      ["Metros", f.min_m2 != null ? "desde " + f.min_m2 + " m²" : "Cualquiera"],
      ["Habitaciones", f.min_beds != null ? "desde " + f.min_beds : "Cualquiera"],
      ["Mascota", f.has_pets ? "Sí, evitar los que no aceptan" : "No"],
      ["Bajas de precio", f.price_drops === false ? "No" : "Sí"]
    ];
    return rows;
  }

  function renderSummary(id, f) {
    var el = $(id); el.innerHTML = "";
    summaryRows(f).forEach(function (r) {
      var d = document.createElement("div");
      var a = document.createElement("span"); a.textContent = r[0];
      var b = document.createElement("b"); b.textContent = r[1];
      d.appendChild(a); d.appendChild(b); el.appendChild(d);
    });
  }

  function initSetup() {
    buildZones();
    fillForm(profile.filters);
    if (profile.name) $("setup-title").textContent = "Hola " + profile.name + ", ¿qué buscás?";
    if (profile.consent_given) $("consent-row").hidden = true;
    $("setup-form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      $("setup-error").hidden = true;
      var btn = $("setup-submit"); btn.disabled = true;
      rpc("save_filters", { p_code: code, p_filters: readFilters(), p_consent: $("f-consent").checked || !!profile.consent_given })
        .then(function (p) {
          var wasLinked = !!profile.telegram_linked;
          profile = p; track("filters_saved");
          btn.disabled = false;
          if (wasLinked || p.telegram_linked) { showDone(); $("edit-saved").hidden = false; } else showTelegram();
        })
        .catch(function (e) { showErr("setup-error", errText(e)); btn.disabled = false; });
    });
  }

  // ---------- Telegram ----------
  function showTelegram() {
    if (profile.telegram_linked) return showDone();
    show("telegram");
    var link = "https://t.me/" + encodeURIComponent(C.BOT_USERNAME) + "?start=" + encodeURIComponent(profile.link_token);
    var btn = $("tg-button"); btn.href = link;
    btn.onclick = function () { track("telegram_click"); $("tg-wait").style.display = "flex"; startPolling(); };
    renderSummary("summary", profile.filters || {});
    if (C.ALLOW_EDIT_FILTERS) {
      $("edit-filters").hidden = false;
      $("edit-filters").onclick = function () { stopPolling(); show("setup"); };
    } else { $("locked-note").hidden = false; }
  }

  function startPolling() {
    stopPolling();
    var tries = 0;
    pollTimer = setInterval(function () {
      if (++tries > 120) return stopPolling();   // ~12 min
      rpc("get_profile", { p_code: code }).then(function (p) {
        if (p && p.telegram_linked) { profile = p; stopPolling(); showDone(); }
      }).catch(function () {});
    }, 6000);
  }
  function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

  function showDone() {
    renderSummary("summary-done", profile.filters || {}); show("done");
    $("edit-saved").hidden = true;
    $("edit-filters-done").onclick = function () { fillForm(profile.filters); show("setup"); window.scrollTo(0, 0); };
  }

  // ---------- Arranque ----------
  function start() {
    $("app-name").textContent = C.APP_NAME || "Alerta de pisos BCN";
    document.title = C.APP_NAME || "Alerta de pisos BCN";
    if (C.INSTAGRAM) { $("ig-link").textContent = "@" + C.INSTAGRAM; $("ig-link").href = "https://instagram.com/" + C.INSTAGRAM; }
    if (C.CONTACT) $("contact-line").textContent = " o escribiéndome a " + C.CONTACT;
    track("landing_view");
    if (!code) return initWaitlist();
    rpc("get_profile", { p_code: code }).then(function (p) {
      if (!p) return show("invalid");
      profile = p; track("code_entered");
      initSetup();
      if (p.telegram_linked) return showDone();
      if (p.filters_saved) return showTelegram();
      show("setup");
    }).catch(function () { show("invalid"); });
  }
  start();
})();
