/* Festival Radar Thailand — static PWA logic. No external scripts, no
 * tracking. All UI strings come from i18n/{ko,en}.json; all data from
 * data/summary.json + data/events.json (relative paths, so the app works
 * both at the repo Pages subpath and at a local root).
 */
(function () {
  "use strict";

  var state = {
    lang: localStorage.getItem("frth-lang") || "ko",
    theme: localStorage.getItem("frth-theme") || "auto",
    city: "all",
    period: "weekend",
    indoor: false,
    free: false,
    highlight: false,
    i18n: null,
    summary: null,
    events: null,
  };
  var openDetails = {};

  function t(path) {
    var cur = state.i18n, parts = path.split(".");
    for (var i = 0; i < parts.length; i++) {
      if (cur == null) return path;
      cur = cur[parts[i]];
    }
    return typeof cur === "string" ? cur : path;
  }

  function sourceLabelFor(v) {
    if (v === "TAT 공식") return t("card.sourceL1");
    if (v === "AIorSI 편집") return t("card.sourceL3");
    return v;
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function el(id) { return document.getElementById(id); }

  function fmtDate(iso) {
    if (!iso) return "";
    var d = new Date(iso + "T00:00:00+07:00");
    var loc = state.lang === "ko" ? "ko-KR" : "en-US";
    return new Intl.DateTimeFormat(loc, {
      month: "numeric", day: "numeric", weekday: "short",
    }).format(d);
  }

  function fmtRange(start, end) {
    if (!start) return "";
    if (!end || end === start) return fmtDate(start);
    return fmtDate(start) + " ~ " + fmtDate(end);
  }

  function fmtDateFull(iso) {
    if (!iso) return "";
    var d = new Date(iso + "T00:00:00+07:00");
    var loc = state.lang === "ko" ? "ko-KR" : "en-US";
    return new Intl.DateTimeFormat(loc, {
      year: "numeric", month: "long", day: "numeric", weekday: "short",
    }).format(d);
  }

  function applyTheme() {
    var theme = state.theme;
    if (theme === "auto") {
      theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    document.documentElement.setAttribute("data-theme", theme);
    var btn = el("theme-toggle");
    if (btn) btn.textContent = theme === "dark" ? t("ui.themeToggleLight") : t("ui.themeToggle");
  }

  function applyI18n() {
    document.documentElement.lang = state.lang === "ko" ? "ko" : "en";
    document.querySelectorAll("[data-i18n]").forEach(function (n) {
      n.textContent = t(n.getAttribute("data-i18n"));
    });
    var langBtn = el("lang-toggle");
    if (langBtn) langBtn.textContent = t("ui.langToggle");
  }

  function pm25Badge(band) {
    if (!band) return '<span class="badge source">' + esc(t("weather.noData")) + "</span>";
    var name = state.lang === "ko" ? band.nameKo : band.nameEn;
    return '<span class="badge pm25" style="background:' + esc(band.color) + '">' +
      esc(name) + " " + esc(String(band.mean)) + "</span>";
  }

  function scoreClass(score) {
    if (score >= 80) return "good";
    if (score >= 60) return "mid";
    return "low";
  }

  function eventName(ev) {
    if (state.lang === "ko") return ev.nameKo || ev.nameEn || ev.nameTh || ev.name || "";
    return ev.nameEn || ev.nameTh || ev.nameKo || ev.name || "";
  }

  function eventThName(ev) {
    var main = eventName(ev);
    var th = ev.nameTh;
    if (th && th !== main) return th;
    if (state.lang === "ko" && ev.nameEn && ev.nameEn !== main) return ev.nameEn;
    return "";
  }

  function mapLink(ev) {
    if (ev.lat == null || ev.lon == null) return null;
    return "https://www.google.com/maps?q=" + encodeURIComponent(ev.lat + "," + ev.lon);
  }

  function renderMeta() {
    var s = state.summary, e = state.events;
    var meta = el("meta-line");
    if (meta && s) {
      meta.textContent = t("app.baseDate") + ": " + fmtDateFull(s.baseDate) +
        " · " + t("app.weekend") + ": " + fmtDate(s.weekend.sat) + " ~ " + fmtDate(s.weekend.sun) +
        " · " + t("app.updatedAt") + ": " + (s.generatedAt || "").slice(0, 16).replace("T", " ");
    }
    var sample = el("notice-sample");
    if (sample) sample.hidden = !(e && e.isSample);
    var offline = el("notice-offline");
    if (offline) offline.hidden = navigator.onLine !== false;
    var drop = el("drop-summary");
    if (drop && s && s.dropSummary) {
      var d = s.dropSummary;
      drop.innerHTML = "<strong>" + esc(t("drop.title")) + "</strong> · " +
        esc(t("drop.rain70")) + " " + d.rain70 + esc(t("drop.count")) + " · " +
        esc(t("drop.pm25Orange")) + " " + d.pm25Orange + esc(t("drop.count")) + " · " +
        esc(t("drop.tentativeOnly")) + " " + d.tentativeOnly + esc(t("drop.count"));
    }
  }

  function renderWeather() {
    var wrap = el("wx-cards");
    if (!wrap || !state.summary) return;
    var cities = state.summary.cities || {};
    var html = "";
    ["bangkok", "chiangmai"].forEach(function (city) {
      var c = cities[city];
      if (!c) return;
      var precip = c.precipMax == null ? t("weather.noData") : c.precipMax + "%";
      var app = c.apparentMax == null ? t("weather.noData") : c.apparentMax + "°C";
      var uv = c.uvMax == null ? t("weather.noData") : c.uvMax;
      html += '<div class="wx-card"><h3>' + esc(t("city." + city)) + "</h3><dl>" +
        "<dt>" + esc(t("weather.precip")) + "</dt><dd>" + esc(precip) + "</dd>" +
        "<dt>" + esc(t("weather.apparent")) + "</dt><dd>" + esc(app) + "</dd>" +
        "<dt>" + esc(t("weather.pm25")) + "</dt><dd>" + pm25Badge(c.pm25Band) + "</dd>" +
        "<dt>" + esc(t("weather.uv")) + "</dt><dd>" + esc(String(uv)) + "</dd>" +
        "</dl></div>";
    });
    wrap.innerHTML = html;
  }

  // Month end must be computed in ICT (UTC+7), not the viewer's timezone.
  // Using local time made a 12/31 event fall outside "this month" for anyone
  // east of UTC+7 (e.g. KST): the local end-of-month was earlier than the
  // event's ICT midnight.
  function ictMonthEnd(baseDate) {
    var y = Number(baseDate.slice(0, 4));
    var m = Number(baseDate.slice(5, 7));
    var lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate();
    var day = (lastDay < 10 ? "0" : "") + lastDay;
    return new Date(baseDate.slice(0, 7) + "-" + day + "T23:59:59+07:00");
  }

  function inPeriod(ev) {
    var s = state.summary;
    if (!s) return true;
    var base = new Date(s.baseDate + "T00:00:00+07:00");
    var start = new Date(ev.startDate + "T00:00:00+07:00");
    var end = new Date((ev.endDate || ev.startDate) + "T00:00:00+07:00");
    var from, to;
    if (state.period === "weekend") {
      from = new Date(s.weekend.sat + "T00:00:00+07:00");
      to = new Date(s.weekend.sun + "T00:00:00+07:00");
    } else if (state.period === "next7") {
      from = base;
      to = new Date(base.getTime() + 6 * 86400000);
    } else if (state.period === "month") {
      from = base;
      to = ictMonthEnd(s.baseDate);
    } else {
      return true;
    }
    return start <= to && end >= from;
  }

  function filtered() {
    var list = (state.events && state.events.festivals) || [];
    return list.filter(function (ev) {
      if (state.city !== "all" && ev.city !== state.city) return false;
      if (!inPeriod(ev)) return false;
      if (state.indoor && ev.indoor !== true) return false;
      if (state.free && ev.free !== true) return false;
      if (state.highlight && !ev.highlight) return false;
      return true;
    });
  }

  function detailHtml(ev, key) {
    var rows = "";
    rows += "<dt>" + esc(t("detail.dates")) + "</dt><dd>" + esc(fmtRange(ev.startDate, ev.endDate)) + "</dd>";
    rows += "<dt>" + esc(t("detail.place")) + "</dt><dd>" + esc(ev.place || t("card.noPlace")) + "</dd>";
    var link = mapLink(ev);
    rows += "<dt>" + esc(t("detail.coords")) + "</dt><dd>" +
      (link ? '<a href="' + esc(link) + '" target="_blank" rel="noopener">' + esc(t("detail.map")) + "</a> (" +
        esc(String(ev.lat)) + ", " + esc(String(ev.lon)) + ")"
        : esc(t("detail.noCoords"))) + "</dd>";
    rows += "<dt>" + esc(t("detail.phone")) + "</dt><dd>" + esc(ev.phone || t("detail.unknown")) + "</dd>";
    rows += "<dt>" + esc(t("detail.website")) + "</dt><dd>" +
      (ev.website ? '<a href="' + esc(ev.website) + '" target="_blank" rel="noopener">' + esc(ev.website) + "</a>"
                  : esc(t("detail.unknown"))) + "</dd>";
    var fee = ev.feeThb ? esc(String(ev.feeThb)) + " THB"
      : (ev.free === true ? esc(t("detail.free")) : esc(t("detail.feeUnknown")));
    rows += "<dt>" + esc(t("detail.fee")) + "</dt><dd>" + fee + "</dd>";
    rows += "<dt>" + esc(t("detail.source")) + "</dt><dd>" +
      (ev.sourceUrl ? '<a href="' + esc(ev.sourceUrl) + '" target="_blank" rel="noopener">' + esc(sourceLabelFor(ev.sourceLabel || ev.source || "")) + "</a>"
                    : esc(sourceLabelFor(ev.sourceLabel || ev.source || ""))) + "</dd>";
    rows += "<dt>" + esc(t("detail.baseDate")) + "</dt><dd>" + esc(fmtDateFull(state.summary ? state.summary.baseDate : "")) + "</dd>";
    var intro = ev.descriptionEn || ev.description || "";
    var notes = (ev.scoreNote || []).map(function (n) {
      return "<li>" + esc(n) + "</li>";
    }).join("");
    return '<div class="detail"><dl>' + rows + "</dl>" +
      (intro ? "<p><strong>" + esc(t("detail.intro")) + "</strong><br>" + esc(intro) + "</p>" : "") +
      (notes ? "<p><strong>" + esc(t("detail.scoreBreakdown")) + "</strong></p><ul>" + notes + "</ul>" : "") +
      "</div>";
  }

  function renderCards() {
    var wrap = el("cards");
    if (!wrap) return;
    var list = filtered();
    if (!list.length) {
      wrap.innerHTML = '<div class="empty"><strong>' + esc(t("empty.title")) + "</strong><br>" +
        esc(t("empty.body")) + "</div>";
      return;
    }
    wrap.innerHTML = list.map(function (ev, i) {
      var key = (ev.nameEn || ev.name || "") + "|" + ev.startDate;
      var open = !!openDetails[key];
      var th = eventThName(ev);
      var precip = ev.precipProb == null ? t("weather.noData") : ev.precipProb + "%";
      var badges = '<span class="badge source">' + esc(sourceLabelFor(ev.sourceLabel || ev.source || "")) + "</span>";
      if (ev.status === "tentative") badges += ' <span class="badge tentative">' + esc(t("card.tentative")) + "</span>";
      else if (ev.status === "confirmed") badges += ' <span class="badge source">' + esc(t("card.confirmed")) + "</span>";
      if (ev.highlight) badges += ' <span class="badge source">★</span>';
      return '<article class="card">' +
        '<div class="score-wrap"><span class="score ' + scoreClass(ev.score) + '">' + esc(String(ev.score)) + "</span>" +
        '<span class="lbl">' + esc(t("card.score")) + "</span></div>" +
        "<h2>" + esc(eventName(ev)) + "</h2>" +
        (th ? '<p class="th-name">' + esc(th) + "</p>" : "") +
        '<div class="row"><span class="k">📅</span><span>' + esc(fmtRange(ev.startDate, ev.endDate)) + "</span></div>" +
        '<div class="row"><span class="k">📍</span><span>' + esc(ev.place || t("card.noPlace")) + "</span></div>" +
        '<div class="row"><span class="k">' + esc(t("weather.precip")) + '</span><span>' + esc(precip) + "</span>" +
        '<span class="k">' + esc(t("weather.pm25")) + "</span><span>" + pm25Badge(ev.pm25Band) + "</span></div>" +
        '<div class="row">' + badges + "</div>" +
        '<button type="button" data-detail="' + i + '" aria-expanded="' + open + '">' +
        esc(open ? t("card.hide") : t("card.details")) + "</button>" +
        (open ? detailHtml(ev, key) : "") +
        "</article>";
    }).join("");
    wrap.querySelectorAll("[data-detail]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var ev = list[Number(btn.getAttribute("data-detail"))];
        var key = (ev.nameEn || ev.name || "") + "|" + ev.startDate;
        openDetails[key] = !openDetails[key];
        renderCards();
      });
    });
  }

  function renderNews() {
    var wrap = el("news-list");
    if (!wrap || !state.events) return;
    var news = state.events.news || [];
    if (!news.length) { wrap.innerHTML = ""; return; }
    wrap.innerHTML = news.map(function (n) {
      return '<li><a href="' + esc(n.link) + '" target="_blank" rel="noopener">' + esc(n.title) + "</a>" +
        (n.date ? " (" + esc(n.date) + ")" : "") + "</li>";
    }).join("");
  }

  function renderAll() {
    applyI18n();
    applyTheme();
    renderMeta();
    renderWeather();
    renderCards();
    renderNews();
  }

  function bindFilters() {
    document.querySelectorAll("[data-city]").forEach(function (b) {
      b.addEventListener("click", function () {
        state.city = b.getAttribute("data-city");
        document.querySelectorAll("[data-city]").forEach(function (x) {
          x.setAttribute("aria-pressed", x === b ? "true" : "false");
        });
        renderCards();
      });
    });
    document.querySelectorAll("[data-period]").forEach(function (b) {
      b.addEventListener("click", function () {
        state.period = b.getAttribute("data-period");
        document.querySelectorAll("[data-period]").forEach(function (x) {
          x.setAttribute("aria-pressed", x === b ? "true" : "false");
        });
        renderCards();
      });
    });
    [["indoor", "filter-indoor"], ["free", "filter-free"], ["highlight", "filter-highlight"]].forEach(function (pair) {
      var b = el(pair[1]);
      if (!b) return;
      b.addEventListener("click", function () {
        state[pair[0]] = !state[pair[0]];
        b.setAttribute("aria-pressed", state[pair[0]] ? "true" : "false");
        renderCards();
      });
    });
    var langBtn = el("lang-toggle");
    if (langBtn) langBtn.addEventListener("click", function () {
      state.lang = state.lang === "ko" ? "en" : "ko";
      localStorage.setItem("frth-lang", state.lang);
      loadI18n().then(renderAll);
    });
    var themeBtn = el("theme-toggle");
    if (themeBtn) themeBtn.addEventListener("click", function () {
      var cur = document.documentElement.getAttribute("data-theme");
      state.theme = cur === "dark" ? "light" : "dark";
      localStorage.setItem("frth-theme", state.theme);
      applyTheme();
    });
  }

  function loadI18n() {
    return fetch("i18n/" + state.lang + ".json").then(function (r) {
      if (!r.ok) throw new Error("i18n " + r.status);
      return r.json();
    }).then(function (j) { state.i18n = j; });
  }

  function loadData() {
    return Promise.all([
      fetch("data/summary.json").then(function (r) {
        if (!r.ok) throw new Error("summary " + r.status);
        return r.json();
      }),
      fetch("data/events.json").then(function (r) {
        if (!r.ok) throw new Error("events " + r.status);
        return r.json();
      }),
    ]).then(function (parts) {
      state.summary = parts[0];
      state.events = parts[1];
    });
  }

  function init() {
    applyTheme();
    bindFilters();
    loadI18n().then(function () {
      applyI18n();
      if (el("cards")) {
        return loadData().then(renderAll).catch(function (err) {
          var wrap = el("cards");
          if (wrap) wrap.innerHTML = '<div class="empty"><strong>' + esc(String(err)) + "</strong></div>";
        });
      }
      renderAll();
    }).catch(function () {
      // i18n failed (offline first load): render with fallback keys.
      if (el("cards")) loadData().then(renderAll).catch(function () {});
    });
    window.addEventListener("online", renderMeta);
    window.addEventListener("offline", renderMeta);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("sw.js").catch(function () {});
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
