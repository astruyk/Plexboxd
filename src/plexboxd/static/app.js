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

  // dateMode: "none" hides the date, "watched" shows when it was last watched.
  function card(item, dateMode) {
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
    var date = dateMode === "watched" ? item.watched : item.rated;
    if (date && dateMode !== "none") {
      var time = el("time", null, niceDate(date));
      time.dateTime = date;
      time.title = dateMode === "watched" ? "Last watched" : "Rated";
      row.appendChild(time);
    }
    meta.appendChild(row);
    root.appendChild(meta);
    return root;
  }

  var sorters = {
    "rated-desc": function (a, b) { return (b.rated || "").localeCompare(a.rated || ""); },
    "rated-asc": function (a, b) { return (a.rated || "9").localeCompare(b.rated || "9"); },
    "watched-desc": function (a, b) { return (b.watched || "").localeCompare(a.watched || ""); },
    "watched-asc": function (a, b) { return (a.watched || "9").localeCompare(b.watched || "9"); },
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
      var mode = sort.value.indexOf("watched") === 0 ? "watched" : "rated";
      for (var i = shown; i < end; i++) frag.appendChild(card(current[i], mode));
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

  // Recently watched: All / Movies / TV, a page of `limit` at a time.
  (function () {
    var grid = document.getElementById("recent-grid");
    var filter = document.getElementById("recent-filter");
    if (!grid || !filter) return;
    var limit = parseInt(grid.getAttribute("data-limit"), 10) || 50;
    var cards = Array.prototype.slice.call(grid.children);
    var buttons = Array.prototype.slice.call(filter.querySelectorAll("button"));
    var empty = document.getElementById("recent-empty");
    var more = document.getElementById("recent-more");
    var current = "all";
    var want = limit;
    function apply(kind) {
      if (kind !== current) want = limit;
      current = kind;
      var shown = 0;
      var matching = 0;
      cards.forEach(function (c) {
        var match = kind === "all" || c.getAttribute("data-kind") === kind;
        if (match) matching++;
        var ok = match && shown < want;
        c.hidden = !ok;
        if (ok) shown++;
      });
      if (more) more.hidden = shown >= matching;
      buttons.forEach(function (b) {
        b.setAttribute("aria-pressed", b.getAttribute("data-kind") === kind ? "true" : "false");
      });
      if (empty) empty.hidden = shown > 0;
    }
    buttons.forEach(function (b) {
      b.addEventListener("click", function () { apply(b.getAttribute("data-kind")); });
    });
    if (more) {
      more.addEventListener("click", function () {
        want += limit;
        apply(current);
      });
    }
    apply(current);
  })();

  // Top rated tabs: server-rendered first, then taken over once ratings.json
  // loads so "Load more" can reach every rated title. Only whole rows are
  // shown while more remain, so the grid is never ragged.
  var TOP_PAGE = 24;
  var shelves = Array.prototype.slice.call(document.querySelectorAll(".shelf")).map(function (grid) {
    return {
      grid: grid,
      kind: grid.getAttribute("data-kind"),
      more: grid.parentNode.querySelector(".more"),
      items: null,
      want: TOP_PAGE
    };
  });

  function columns(grid) {
    var style = getComputedStyle(grid);
    return style.display === "grid" ? style.gridTemplateColumns.split(" ").length : 0;
  }

  fitShelves = function () {
    shelves.forEach(function (s) {
      var cols = columns(s.grid);
      if (!cols) return; // tab not visible yet
      var total = s.items ? s.items.length : s.grid.children.length;
      var show = Math.min(s.want, total);
      if (show < total && show > cols) show -= show % cols;
      if (s.items) {
        while (s.grid.children.length > show) s.grid.removeChild(s.grid.lastChild);
        var frag = document.createDocumentFragment();
        for (var i = s.grid.children.length; i < show; i++) frag.appendChild(card(s.items[i], "none"));
        s.grid.appendChild(frag);
        s.more.hidden = show >= total;
      } else {
        Array.prototype.forEach.call(s.grid.children, function (c, i) { c.hidden = i >= show; });
      }
    });
  };

  function initShelves(items) {
    shelves.forEach(function (s) {
      // items arrive newest-rated first; a stable sort keeps that order within each rating.
      s.items = items
        .filter(function (it) { return it.type === s.kind; })
        .sort(function (a, b) { return b.stars - a.stars; });
      s.grid.textContent = "";
      s.more.addEventListener("click", function () {
        s.want = s.grid.children.length + TOP_PAGE;
        fitShelves();
      });
    });
    fitShelves();
  }

  (function () {
    var timer;
    window.addEventListener("resize", function () {
      clearTimeout(timer);
      timer = setTimeout(fitShelves, 100);
    });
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

  var ratingsGrid = document.getElementById("grid");
  if (ratingsGrid || shelves.length) {
    fetch("data/ratings.json")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var items = data.items || [];
        initShelves(items);
        if (ratingsGrid) initRatings(items);
      })
      .catch(function () {
        var count = document.getElementById("count");
        if (count) count.textContent = "Could not load ratings.";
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
