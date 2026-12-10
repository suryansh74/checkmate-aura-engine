/* Shared top navigation of the Checkmate Aura app (game browser, puzzle studio, ...).
   To add a page/tab later (e.g. the style 2 and style 1 studios), add one line to TABS - every page that loads this file gets it. */
(function () {
  var TABS = [
    {href: "/", label: "Game browser", match: function (p) { return p === "/" || p.indexOf("/video") === 0; }},
    {href: "/studio", label: "Puzzle Studio · style 3", match: function (p) { return p.indexOf("/studio") === 0 && p.indexOf("/studio/memes") !== 0; }},
    {href: "/studio/memes", label: "Memes", match: function (p) { return p.indexOf("/studio/memes") === 0; }},
    // {href: "/studio2", label: "Reach edit · style 2", match: ...},
    // {href: "/studio1", label: "Legend edit · style 1", match: ...},
  ];
  var css = ".aura-nav{display:flex;gap:4px;align-items:center;background:#0b0d10;border-bottom:1px solid #2a2d33;padding:0 14px;font:13px system-ui,-apple-system,Segoe UI,Roboto,sans-serif}" +
    ".aura-nav b{color:#faca4c;margin-right:14px;padding:9px 0;font-size:13px}" +
    ".aura-nav a{color:#9aa0a8;text-decoration:none;padding:9px 12px;border-bottom:2px solid transparent}" +
    ".aura-nav a:hover{color:#fff}.aura-nav a.on{color:#fff;border-bottom-color:#faca4c}";
  var st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  var nav = document.createElement("nav"); nav.className = "aura-nav";
  var b = document.createElement("b"); b.textContent = "Checkmate Aura"; nav.appendChild(b);
  TABS.forEach(function (t) {
    var a = document.createElement("a"); a.href = t.href; a.textContent = t.label;
    if (t.match(location.pathname)) a.className = "on";
    nav.appendChild(a);
  });
  document.body.insertBefore(nav, document.body.firstChild);
})();
