(function () {
  var input = document.getElementById("search");
  var results = document.getElementById("results");
  var menu = document.getElementById("menu");
  var root = document.body.dataset.root || "";
  var nav = document.getElementById("nav");
  var toggle = document.getElementById("menu-toggle");
  toggle.addEventListener("click", function () {
    var open = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  function render(query) {
    var terms = query.toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) {
      results.hidden = true; menu.hidden = false; nav.classList.remove("searching"); return;
    }
    var hits = window.SITE_SEARCH.map(function (page) {
      var hay = (page.title + " " + page.text).toLowerCase();
      var score = 0;
      for (var i = 0; i < terms.length; i++) {
        if (hay.indexOf(terms[i]) < 0) return null;
        score += page.title.toLowerCase().indexOf(terms[i]) >= 0 ? 10 : 1;
      }
      return { page: page, score: score };
    }).filter(Boolean).sort(function (a, b) { return b.score - a.score; }).slice(0, 20);
    results.innerHTML = "";
    if (!hits.length) {
      var none = document.createElement("li");
      none.textContent = __NO_RESULTS__;
      results.appendChild(none);
    }
    hits.forEach(function (hit) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = root + hit.page.path;
      a.textContent = hit.page.title;
      var at = hit.page.text.toLowerCase().indexOf(terms[0]);
      var small = document.createElement("small");
      small.textContent = hit.page.text.slice(Math.max(0, at - 40), at + 80);
      a.appendChild(small);
      li.appendChild(a);
      results.appendChild(li);
    });
    results.hidden = false; menu.hidden = true; nav.classList.add("searching");
  }
  input.addEventListener("input", function () { render(input.value); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter") { var first = results.querySelector("a"); if (first) location.href = first.href; }
    if (e.key === "Escape") { input.value = ""; render(""); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "/" && document.activeElement !== input) { e.preventDefault(); input.focus(); }
  });
})();

/* Long tables get a filter: rows that don't contain the words hide. */
(function () {
  document.querySelectorAll("main table").forEach(function (table) {
    var rows = table.tBodies.length ? table.tBodies[0].rows : [];
    var edges = document.body.dataset.page === "dependencies.html";
    if (rows.length < (edges ? 2 : 8)) return;
    var input = document.createElement("input");
    input.type = "search";
    input.className = "table-filter";
    input.placeholder = __FILTER__;
    input.setAttribute("aria-label", __FILTER__);
    table.parentNode.insertBefore(input, table);
    input.addEventListener("input", function () {
      var terms = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      Array.prototype.forEach.call(rows, function (row) {
        var text = row.textContent.toLowerCase();
        row.hidden = !terms.every(function (term) { return text.indexOf(term) >= 0; });
      });
    });
  });
})();

/* Folding: <h2 data-fold="section"> folds its section; data-fold="children"
   folds each of its <h3> subsections. Anchors open what they point into. */
(function () {
  function until(start, stop) {
    var out = [];
    for (var n = start.nextElementSibling; n && !stop(n); n = n.nextElementSibling) out.push(n);
    return out;
  }
  function fold(heading, nodes) {
    var details = document.createElement("details");
    var summary = document.createElement("summary");
    heading.parentNode.insertBefore(details, heading);
    summary.appendChild(heading);
    details.appendChild(summary);
    nodes.forEach(function (n) { details.appendChild(n); });
  }
  function isH2(n) { return n.tagName === "H2"; }
  document.querySelectorAll("main h2[data-fold]").forEach(function (h2) {
    if (h2.dataset.fold === "section") {
      fold(h2, until(h2, isH2));
      return;
    }
    until(h2, isH2).filter(function (n) { return n.tagName === "H3"; }).forEach(function (h3) {
      fold(h3, until(h3, function (n) { return n.tagName === "H3" || isH2(n); }));
    });
  });
  function reveal() {
    var id = decodeURIComponent(location.hash.slice(1));
    var target = id && document.getElementById(id);
    for (var n = target; n; n = n.parentElement) if (n.tagName === "DETAILS") n.open = true;
    if (target) target.scrollIntoView();
  }
  window.addEventListener("hashchange", reveal);
  window.addEventListener("beforeprint", function () {
    document.querySelectorAll("main details").forEach(function (d) { d.open = true; });
  });
  reveal();
})();

/* Diagrams, once Mermaid has drawn them: a state or a transition shows its
   row in the tables below; a node named like a link of the page follows it,
   and on the dependencies page it filters the table of edges instead. */
window.siteDiagrams = function () {
  var page = document.body.dataset.page || "";
  function section(el) {
    var nodes = [];
    var start = el.closest("pre") || el;
    for (var n = start.nextElementSibling; n && n.tagName !== "H2"; n = n.nextElementSibling) nodes.push(n);
    return nodes;
  }
  function rowFor(nodes, name) {
    for (var i = 0; i < nodes.length; i++) {
      var tables = nodes[i].tagName === "TABLE" ? [nodes[i]] : nodes[i].querySelectorAll ? nodes[i].querySelectorAll("table") : [];
      for (var j = 0; j < tables.length; j++) {
        var rows = tables[j].tBodies.length ? tables[j].tBodies[0].rows : [];
        for (var k = 0; k < rows.length; k++) {
          var code = rows[k].cells[0] && rows[k].cells[0].querySelector("code");
          if (code && code.textContent === name) return rows[k];
        }
      }
    }
    return null;
  }
  function show(row) {
    row.scrollIntoView({ block: "center", behavior: "smooth" });
    row.classList.remove("flash"); void row.offsetWidth; row.classList.add("flash");
  }
  function clickable(el, action) {
    el.classList.add("clickable");
    el.setAttribute("tabindex", "0");
    el.setAttribute("role", "link");
    el.addEventListener("click", action);
    el.addEventListener("keydown", function (e) { if (e.key === "Enter") action(); });
  }
  var links = {};
  document.querySelectorAll("main a[href]").forEach(function (a) {
    var key = a.textContent.trim();
    if (key && !(key in links)) links[key] = a;
  });
  document.querySelectorAll("pre.mermaid svg").forEach(function (svg) {
    var nodes = section(svg);
    var states = svg.getAttribute("aria-roledescription") === "stateDiagram";
    svg.querySelectorAll("g.node").forEach(function (g) {
      var match = states && /state-(.+)-\d+$/.exec(g.id || "");
      var name = match ? match[1] : (g.textContent || "").trim();
      var row = rowFor(nodes, name);
      if (row) { clickable(g, function () { show(row); }); return; }
      var link = links[name];
      if (!link) return;
      if (page === "dependencies.html") {
        var filter = nodes.filter(function (n) { return n.classList && n.classList.contains("table-filter"); })[0];
        if (filter) {
          clickable(g, function () {
            filter.value = filter.value === name ? "" : name;
            filter.dispatchEvent(new Event("input"));
            filter.scrollIntoView({ block: "center", behavior: "smooth" });
          });
          return;
        }
      }
      clickable(g, function () { location.href = link.href; });
    });
    if (!states) return;
    svg.querySelectorAll(".edgeLabel").forEach(function (label) {
      var name = (label.textContent || "").trim();
      var row = name && rowFor(nodes, name);
      if (row) clickable(label, function () { show(row); });
    });
  });
};
