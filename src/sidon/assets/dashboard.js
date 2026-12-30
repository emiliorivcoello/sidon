// SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
// SPDX-License-Identifier: AGPL-3.0-only
(function () {
  "use strict";
  var doc = document, root = doc.documentElement;
  root.classList.add("js");
  var all = function (s, e) { return Array.prototype.slice.call((e || doc).querySelectorAll(s)); };
  // The page shows a month or a year. Each of the 2 lists keeps its place.
  var lists = { month: all("[data-pick-month]"), year: all("[data-pick-year]") }, modes = all("[data-pick-mode]"), mode = "month", tabs = all("[data-pick-tab]"), steps = all("[data-step]");
  var row = doc.querySelector("nav div"), title = doc.getElementById("title"), when = doc.getElementById("when"), updated = when && when.textContent;
  var at = { month: Math.max(0, lists.month.findIndex(function (b) { return b.getAttribute("aria-pressed") === "true"; })), year: lists.year.length - 1 }, tab = 0;
  var still = matchMedia("(prefers-reduced-motion:reduce)"), wide = matchMedia("(min-width:768px)"), lens = "all";
  // The bar of a phone has no place for the last tab, the Analysis. The Overview opens it and stays marked.
  var inBar = tabs.filter(function (b) { return !b.classList.contains("side"); }).length;

  function yearOf(b) { return (b.dataset.pickMonth || b.dataset.pickYear).slice(0, 4); }
  function show() {
    if (!lists.month.length) return;
    var pick = lists[mode][at[mode]], key = pick.dataset.pickMonth || pick.dataset.pickYear;
    all("[data-month]").forEach(function (e) { e.hidden = e.dataset.month !== key; });
    all("[data-tab]").forEach(function (e) { e.hidden = e.dataset.tab !== tabs[tab].dataset.pickTab; });
    ["month", "year"].forEach(function (m) {
      lists[m].forEach(function (b, n) { b.setAttribute("aria-pressed", n === at[m]); });
      if (lists[m].length) lists[m][0].parentNode.hidden = m !== mode;
    });
    modes.forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.pickMode === mode); });
    var mark = wide.matches || tab < inBar ? tab : 0;
    tabs.forEach(function (b, n) { b.setAttribute("aria-pressed", n === mark); });
    // All spending or only the bills. A month without bills has no such choice.
    all("[data-lens]").forEach(function (e) { e.hidden = e.dataset.lens !== lens; });
    all("[data-pick-lens]").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.pickLens === lens); });
    title.textContent = pick.dataset.name;
    if (when) when.textContent = pick.dataset.when || updated;
    steps[0].disabled = !at[mode]; steps[1].disabled = at[mode] === lists[mode].length - 1;
    steps[0].setAttribute("aria-label", "The " + mode + " before"); steps[1].setAttribute("aria-label", "The next " + mode);
    row.style.setProperty("--tab-i", mark);
    hide();
  }
  function center(smooth) {
    var b = lists[mode][at[mode]], bar = b.parentNode;
    bar.scrollTo({ left: b.offsetLeft - (bar.clientWidth - b.offsetWidth) / 2, behavior: smooth ? "smooth" : "auto" });
  }
  // A new period comes from the side on which it lies.
  function enter(way) {
    if (still.matches || !doc.body.animate) return;
    all("section:not([hidden])").forEach(function (e) {
      e.animate([{ opacity: 0, transform: way ? "translateX(" + way * 28 + "px)" : "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 220, easing: "cubic-bezier(.2,.7,.2,1)" });
    });
  }
  function toPeriod(n) {
    if (n < 0 || n >= lists[mode].length) return;
    var way = Math.sign(n - at[mode]);
    at[mode] = n; show(); center(true);
    if (way) enter(way);
  }
  // From a month to its year, and from another year to its last month.
  function toMode(m) {
    if (m === mode || !lists[m].length) return;
    var y = yearOf(lists[mode][at[mode]]);
    if (yearOf(lists[m][at[m]]) !== y) lists[m].forEach(function (b, n) { if (yearOf(b) === y && !b.classList.contains("part")) at[m] = n; });
    mode = m; show(); center(); enter(0);
  }
  function toTab(n) { tab = n; show(); scrollTo(0, 0); }
  ["month", "year"].forEach(function (m) { lists[m].forEach(function (b, n) { b.addEventListener("click", function () { toPeriod(n); }); }); });
  modes.forEach(function (b) { b.addEventListener("click", function () { toMode(b.dataset.pickMode); }); });
  tabs.forEach(function (b, n) { b.addEventListener("click", function () { toTab(n); }); });
  all("[data-pick-lens]").forEach(function (b) { b.addEventListener("click", function () { lens = b.dataset.pickLens; show(); }); });
  wide.addEventListener("change", show);
  steps.forEach(function (b, n) { b.addEventListener("click", function () { toPeriod(at[mode] + (n ? 1 : -1)); }); });
  doc.addEventListener("keydown", function (e) {
    if (!e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey && /^Arrow(Left|Right)$/.test(e.key)) toPeriod(at[mode] + (e.key === "ArrowLeft" ? -1 : 1));
  });
  // A finger that moves to the side goes to the next period. In a chart, in the pills and in the tab bar, it has other work.
  // At the edge of the screen, the phone itself uses it to go back.
  var from = null;
  doc.addEventListener("touchstart", function (e) {
    var t = e.touches[0], busy = e.touches.length > 1 || (e.target.closest && e.target.closest(".chart,.period,nav,#pin,.opening"));
    from = busy || t.clientX < 24 || t.clientX > innerWidth - 24 ? null : { x: t.clientX, y: t.clientY };
  }, { passive: true });
  doc.addEventListener("touchmove", function (e) {
    if (!from) return;
    var x = e.touches[0].clientX - from.x, y = e.touches[0].clientY - from.y;
    if (Math.abs(y) > 90 && Math.abs(y) > Math.abs(x)) from = null;
    else if (Math.abs(x) > 60 && Math.abs(x) > 1.5 * Math.abs(y)) { from = null; toPeriod(at[mode] + (x < 0 ? 1 : -1)); }
  }, { passive: true });
  ["touchend", "touchcancel"].forEach(function (n) { doc.addEventListener(n, function () { from = null; }); });

  // A finger can hold the lens of the tab bar and move it.
  var held = null;
  function place(e) { var b = row.getBoundingClientRect(); return Math.max(0, Math.min(inBar - 1, (e.clientX - b.left) / b.width * inBar - 0.5)); }
  if (row) {
    row.addEventListener("pointerdown", function (e) { held = getComputedStyle(row).flexDirection === "row" ? { x: e.clientX } : null; });
    row.addEventListener("pointermove", function (e) {
      if (!held || !held.moved && Math.abs(e.clientX - held.x) < 9) return;
      held.moved = true; row.classList.add("held"); row.style.setProperty("--tab-i", place(e));
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach(function (n) {
      row.addEventListener(n, function (e) {
        var moved = held && held.moved; held = null; row.classList.remove("held");
        if (moved) { if (n === "pointerup") toTab(Math.round(place(e))); else show(); }
      });
    });
  }

  // Charts: the readout shows the month that is nearest to the finger, the mouse or the focus.
  function make(name, id) { var e = doc.createElement(name); if (id) e.id = id; return e; }
  var tip = make("div", "tip"), guide = make("i"), dot = make("i"), live = null, later = 0;
  tip.hidden = true; tip.setAttribute("role", "status"); guide.className = "guide"; dot.className = "dot"; doc.body.appendChild(tip);
  all(".hit").forEach(function (h) { var t = h.firstChild; h.setAttribute("aria-label", t.textContent); t.remove(); });
  function hide() { clearTimeout(later); tip.hidden = true; if (live) live.classList.remove("scrub"); live = null; }
  function read(hit) {
    var chart = hit.closest(".chart"), svg = hit.ownerSVGElement, box = svg.getBoundingClientRect(), k = box.width / svg.viewBox.baseVal.width;
    var x = hit.dataset.x * k, text = hit.getAttribute("aria-label"), jump = tip.hidden || live !== chart;
    clearTimeout(later);
    if (live && live !== chart) live.classList.remove("scrub");
    live = chart; tip.hidden = false; tip.textContent = "";
    text.split("\n").forEach(function (t) { var s = make("span"); s.textContent = t; tip.appendChild(s); });
    var moves = [[tip, Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, box.left + x - tip.offsetWidth / 2)), Math.max(8, box.top - tip.offsetHeight + 4)]];
    if (hit.dataset.y) {
      chart.appendChild(guide); chart.appendChild(dot); chart.classList.add("scrub");
      moves.push([guide, x, 0], [dot, x, hit.dataset.y * k]);
    }
    moves.forEach(function (m) {
      if (jump) m[0].style.transition = "none";
      m[0].style.transform = "translate(" + m[1] + "px," + m[2] + "px)";
      if (jump) { m[0].getBoundingClientRect(); m[0].style.transition = ""; }
    });
  }
  function near(e) {
    var chart = e.target.closest && e.target.closest(".chart");
    if (!chart) { if (e.pointerType === "mouse") hide(); return; }
    var svg = chart.querySelector("svg"), box = svg.getBoundingClientRect(), x = (e.clientX - box.left) / box.width * svg.viewBox.baseVal.width;
    read(all(".hit", chart).reduce(function (a, b) { return Math.abs(b.dataset.x - x) < Math.abs(a.dataset.x - x) ? b : a; }));
  }
  ["pointermove", "pointerdown"].forEach(function (n) { doc.addEventListener(n, near); });
  doc.addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") later = setTimeout(hide, 1200); });
  doc.addEventListener("pointercancel", hide);
  doc.addEventListener("focusin", function (e) { if (e.target.matches(".hit")) read(e.target); else if (e.target.id !== "tick") hide(); });

  // The title fades what is under it, and a soft light follows the mouse in a card.
  var lit = null;
  addEventListener("scroll", function () { root.classList.toggle("scrolled", scrollY > 8); if (doc.activeElement.matches(".hit:focus-visible")) read(doc.activeElement); else hide(); }, { passive: true });
  doc.addEventListener("pointermove", function (e) {
    var card = e.pointerType === "mouse" && e.target.closest ? e.target.closest(".card") : null;
    if (lit && lit !== card) lit.classList.remove("lit");
    if ((lit = card)) { var b = card.getBoundingClientRect(); card.style.setProperty("--gx", e.clientX - b.left + "px"); card.style.setProperty("--gy", e.clientY - b.top + "px"); card.classList.add("lit"); }
  }, { passive: true });

  // Hidden amounts. 1 tap hides them. In the locked page, they come back only with Face ID or the passcode.
  var eye = doc.getElementById("eye"), lock = window.sidonLock, off = false, masked = [], sign = doc.querySelector("main").dataset.sign || "";
  var FIGURE = new RegExp("[+\u2212-]?(?:" + sign.replace(/[$.*+?^()|[\]\\]/g, "\\$&") + ")\\s?[\\d.,]*\\d[KM]?|[+\u2212-]?\\d[\\d.,]*\\s?%", "g");
  function points(s) { return s.replace(/^(?:[+\u2212-]|[\u2191\u2193] )/, "").replace(/\d/g, "\u2022"); }
  function hideText(s, whole) { return whole ? points(s) : s.replace(FIGURE, points); }
  function amounts(hidden) {
    off = hidden;
    if (off) {
      var walk = doc.createTreeWalker(doc.querySelector("main"), NodeFilter.SHOW_TEXT), t;
      while ((t = walk.nextNode())) {
        var p = t.parentElement, now = hideText(t.data, p.closest(".num,.chart svg,.donut"));
        if (now !== t.data && !p.closest(".period")) { masked.push([t, t.data]); t.data = now; }
      }
      all(".hit").forEach(function (h) { masked.push([h, h.getAttribute("aria-label")]); h.setAttribute("aria-label", hideText(h.getAttribute("aria-label"))); });
    } else {
      masked.forEach(function (m) { if (m[0].nodeType === 3) m[0].data = m[1]; else m[0].setAttribute("aria-label", m[1]); });
      masked = [];
    }
    root.classList.toggle("secret", off); hide();
    eye.setAttribute("aria-pressed", off); eye.setAttribute("aria-label", off ? "Show amounts" : "Hide amounts");
    try { if (off) localStorage.setItem("sidon-hide", "1"); else localStorage.removeItem("sidon-hide"); } catch (e) { /* It stays for this visit only. */ }
  }
  function askPasscode() {
    var typed = "", busy = false, box = make("div", "pin"), dots = make("div"), say = make("p"), pad = make("div"), name = make("h2");
    box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Passcode"); name.textContent = "Enter Passcode to show amounts"; dots.className = "dots"; pad.className = "pad"; say.setAttribute("role", "status");
    for (var n = 0; n < lock.digits; n += 1) dots.appendChild(make("i"));
    function draw() { all("i", dots).forEach(function (d, i) { d.className = i < typed.length ? "on" : ""; }); }
    function close() { box.remove(); doc.removeEventListener("keydown", keys, true); eye.focus(); }
    function press(k) {
      if (busy) return;
      if (k === "Cancel") { close(); return; }
      typed = k === "Delete" ? typed.slice(0, -1) : typed + k; draw();
      if (typed.length < lock.digits) return;
      busy = true;
      lock.check(typed).then(function (good) { busy = false; typed = ""; draw(); if (good) { close(); amounts(false); } else say.textContent = "Wrong passcode"; });
    }
    function keys(e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (/^[0-9]$/.test(e.key)) press(e.key); else if (e.key === "Backspace") press("Delete"); else if (e.key === "Escape") press("Cancel"); else return;
      e.preventDefault(); e.stopPropagation();
    }
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "Cancel", "0", "Delete"].forEach(function (k) {
      var b = make("button"); b.type = "button"; b.textContent = k; if (k.length > 1) b.className = "text";
      b.addEventListener("click", function () { press(k); }); pad.appendChild(b);
    });
    [name, dots, say, pad].forEach(function (e) { box.appendChild(e); });
    doc.body.appendChild(box); doc.addEventListener("keydown", keys, true); pad.firstChild.focus({ preventScroll: true });
  }
  if (eye) eye.addEventListener("click", function () {
    if (!off) amounts(true);
    else if (!lock) amounts(false);  // The file on the computer has no lock.
    else if (lock.ready()) lock.face().then(function (good) { if (good) amounts(false); else askPasscode(); });
    else askPasscode();
  });
  // Face ID can go on and off at the end of the page.
  if (lock && doc.querySelector("footer")) lock.can.then(function (can) {
    if (!can) return;
    var b = make("button"), draw = function () { b.textContent = lock.ready() ? "Turn off " + lock.name : "Open Sidon with " + lock.name; };
    b.type = "button"; b.id = "face"; draw(); doc.querySelector("footer").appendChild(b);
    b.addEventListener("click", function () { if (lock.ready()) { lock.forget(); draw(); } else lock.add().then(draw); });
  });
  // A card of the Overview opens a tab. A row can also name the card on that tab.
  all("[data-to]").forEach(function (b) {
    b.addEventListener("click", function () {
      var to = b.dataset.go && doc.querySelector("[data-month]:not([hidden]) ." + b.dataset.go);
      toTab(tabs.findIndex(function (t) { return t.dataset.pickTab === b.dataset.to; }));
      if (to) to.scrollIntoView();
    });
  });

  // The opening. The mark fills from left to right, then the name comes. The logo goes to the top left corner and stays there.
  function opening() {
    var real = doc.querySelector(".brand .logo"), box = make("div"), move = make("div"), pale = real.cloneNode(true), full = real.cloneNode(true), plays;
    function end() {
      plays.forEach(function (a) { a.cancel(); });
      box.remove(); root.classList.remove("opens"); removeEventListener("keydown", end, true);
    }
    box.className = "opening"; box.setAttribute("aria-hidden", "true"); pale.classList.add("pale");
    move.appendChild(pale); move.appendChild(full); box.appendChild(move); doc.body.appendChild(box);
    var from = move.getBoundingClientRect(), to = real.getBoundingClientRect(), k = to.height / from.height;
    var there = "translate(" + (to.left + to.width / 2 - from.left - from.width / 2) + "px," + (to.top + to.height / 2 - from.top - from.height / 2) + "px) scale(" + k + ")";
    // The mark takes 18.4% of the width of the logo. At first, it stands alone in the middle.
    var alone = "translateX(40.8%)", soft = "cubic-bezier(.4,0,.2,1)", time = { duration: 1500, fill: "both" };
    plays = [
      move.animate([{ transform: alone, offset: 0 }, { transform: alone, offset: 0.4, easing: soft }, { transform: "none", offset: 0.62 }, { transform: "none", offset: 0.7, easing: soft }, { transform: there, offset: 0.94 }, { transform: there, offset: 1 }], time),
      full.animate([{ clipPath: "inset(0 100% 0 0)", offset: 0, easing: "cubic-bezier(.4,0,.2,1)" }, { clipPath: "inset(0 81% 0 0)", offset: 0.4, easing: soft }, { clipPath: "inset(0 0% 0 0)", offset: 0.62 }, { clipPath: "inset(0 0% 0 0)", offset: 1 }], time),
      doc.querySelector("main").animate([{ opacity: 0, offset: 0 }, { opacity: 0, offset: 0.82 }, { opacity: 1, offset: 1 }], time)
    ];
    plays[0].onfinish = end;
    // A press ends the opening. It does nothing on the page behind it.
    box.addEventListener("click", end); addEventListener("keydown", end, true);
  }

  try { if (eye && localStorage.getItem("sidon-hide")) amounts(true); } catch (e) { /* no storage */ }
  root.classList.remove("hold");
  show();
  if (lists.month.length) center();
  if (root.classList.contains("opens")) { if (root.animate && !doc.hidden) opening(); else root.classList.remove("opens"); }
})();
