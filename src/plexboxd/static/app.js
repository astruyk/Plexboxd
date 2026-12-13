(function () {
  "use strict";

  var PAGE = 120;
  var fitShelves = function () {};
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function niceDate(iso) {
    if (!iso) return "";
    var p = iso.split("-");
    return MONTHS[parseInt(p[1], 10) - 1] + " " + parseInt(p[2], 10) + ", " + p[0];
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function safeUrl(url) {
    return typeof url === "string" && url.indexOf("https://") === 0 ? url : null;
  }

  function card(item) {
    var url = safeUrl(item.url);
    var root = el(url ? "a" : "div", "card");
    if (url) {
      root.href = url;
      root.target = "_blank";
      root.rel = "noopener noreferrer";
    }
    var poster = el("div", "poster");
    if (item.poster) {
      var img = el("img");
      img.src = item.poster;
      img.alt = "";
      img.loading = "lazy";
      img.width = 300;
      img.height = 450;
      poster.appendChild(img);
    } else {
      poster.appendChild(el("span", "noposter", item.title));
    }
    root.appendChild(poster);

    var meta = el("div", "meta");
    meta.appendChild(el("span", "title", item.title));
    var sub = item.type === "episode" ? item.sub : item.year;
    if (sub) meta.appendChild(el("span", "sub", sub));
    var row = el("span", "row");
    var stars = el("span", "stars");
    stars.style.setProperty("--pct", (item.stars / 5) * 100 + "%");
    stars.setAttribute("role", "img");
    stars.setAttribute("aria-label", item.stars + " out of 5 stars");
    row.appendChild(stars);
    if (item.rated) {
      var time = el("time", null, niceDate(item.rated));
      time.dateTime = item.rated;
      row.appendChild(time);
    }
    meta.appendChild(row);
    root.appendChild(meta);
    return root;
  }

  var sorters = {
    "rated-desc": function (a, b) { return (b.rated || "").localeCompare(a.rated || ""); },
    "rated-asc": function (a, b) { return (a.rated || "9").localeCompare(b.rated || "9"); },
    "stars-desc": function (a, b) { return b.stars - a.stars; },
    "stars-asc": function (a, b) { return a.stars - b.stars; },
    "year-desc": function (a, b) { return (b.year || 0) - (a.year || 0); },
    "year-asc": function (a, b) { return (a.year || 9999) - (b.year || 9999); },
    "title-asc": function (a, b) { return a.title.localeCompare(b.title); }
  };

  function initRatings(items) {
    var grid = document.getElementById("grid");
    var more = document.getElementById("more");
    var count = document.getElementById("count");
    var q = document.getElementById("q");
    var type = document.getElementById("type");
    var min = document.getElementById("min");
    var sort = document.getElementById("sort");
    var current = [];
    var shown = 0;

    function showMore() {
      var frag = document.createDocumentFragment();
      var end = Math.min(shown + PAGE, current.length);
      for (var i = shown; i < end; i++) frag.appendChild(card(current[i]));
      grid.appendChild(frag);
      shown = end;
      more.hidden = shown >= current.length;
    }

    function apply() {
      var text = q.value.trim().toLowerCase();
      var kind = type.value;
      var threshold = parseFloat(min.value);
      current = items.filter(function (it) {
        if (kind === "main" ? it.type === "episode" : kind !== "all" && it.type !== kind) return false;
        if (threshold > 0 && it.stars < threshold) return false;
        if (threshold < 0 && it.stars > -threshold) return false;
        if (text && (it.title + " " + (it.sub || "")).toLowerCase().indexOf(text) === -1) return false;
        return true;
      });
      // Array.prototype.sort is stable, so ties keep "recently rated" order.
      current.sort(sorters[sort.value] || sorters["rated-desc"]);
      grid.textContent = "";
      shown = 0;
      count.textContent = current.length + (current.length === 1 ? " title" : " titles");
      showMore();
    }

    var timer;
    q.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(apply, 120);
    });
    [type, min, sort].forEach(function (c) { c.addEventListener("change", apply); });
    more.addEventListener("click", showMore);
    apply();
  }

  // Recently watched: All / Movies / TV, showing the newest `limit` matches.
  (function () {
    var grid = document.getElementById("recent-grid");
    var filter = document.getElementById("recent-filter");
    if (!grid || !filter) return;
    var limit = parseInt(grid.getAttribute("data-limit"), 10) || 50;
    var cards = Array.prototype.slice.call(grid.children);
    var buttons = Array.prototype.slice.call(filter.querySelectorAll("button"));
    var empty = document.getElementById("recent-empty");
    function apply(kind) {
      var shown = 0;
      cards.forEach(function (c) {
        var ok = (kind === "all" || c.getAttribute("data-kind") === kind) && shown < limit;
        c.hidden = !ok;
        if (ok) shown++;
      });
      buttons.forEach(function (b) {
        b.setAttribute("aria-pressed", b.getAttribute("data-kind") === kind ? "true" : "false");
      });
      if (empty) empty.hidden = shown > 0;
    }
    buttons.forEach(function (b) {
      b.addEventListener("click", function () { apply(b.getAttribute("data-kind")); });
    });
  })();

  // Top rated shelves: show only whole rows so the grid is never ragged.
  (function () {
    var shelves = Array.prototype.slice.call(document.querySelectorAll(".shelf"));
    if (!shelves.length) return;
    function fit() {
      shelves.forEach(function (shelf) {
        var cards = Array.prototype.slice.call(shelf.children);
        var style = getComputedStyle(shelf);
        var show = cards.length; // phones: sideways scroll, show everything
        if (style.display === "grid") {
          var cols = style.gridTemplateColumns.split(" ").length;
          if (show > cols) show -= show % cols;
        }
        cards.forEach(function (c, i) { c.hidden = i >= show; });
      });
    }
    var timer;
    window.addEventListener("resize", function () {
      clearTimeout(timer);
      timer = setTimeout(fit, 100);
    });
    fitShelves = fit;
  })();

  // Tabs, driven by the URL hash so each tab can be linked to directly.
  (function () {
    var links = Array.prototype.slice.call(document.querySelectorAll("nav a[data-tab]"));
    var ids = links.map(function (a) { return a.getAttribute("data-tab"); });
    function show() {
      var id = location.hash.slice(1);
      if (ids.indexOf(id) === -1) id = ids[0];
      ids.forEach(function (t) {
        var section = document.getElementById(t);
        if (section) section.classList.toggle("active", t === id);
      });
      links.forEach(function (a) {
        if (a.getAttribute("data-tab") === id) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
      });
      fitShelves(); // column count is only measurable once the tab is visible
    }
    links.forEach(function (a) {
      a.addEventListener("click", function (e) {
        e.preventDefault();
        var hash = "#" + a.getAttribute("data-tab");
        if (location.hash !== hash) history.pushState(null, "", hash);
        show();
      });
    });
    window.addEventListener("popstate", show);
    window.addEventListener("hashchange", show);
    show();
  })();

  if (document.getElementById("grid")) {
    fetch("data/ratings.json")
      .then(function (r) { return r.json(); })
      .then(function (data) { initRatings(data.items || []); })
      .catch(function () {
        document.getElementById("count").textContent = "Could not load ratings.";
      });
  }

  fetch("data/build.json")
    .then(function (r) { return r.json(); })
    .then(function (b) {
      var d = new Date(b.generated);
      if (!isNaN(d)) {
        document.getElementById("updated").textContent =
          "Updated " + d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
      }
    })
    .catch(function () {});
})();
