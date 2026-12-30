// SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
// SPDX-License-Identifier: AGPL-3.0-only
// A small tap for the finger, each time that somebody presses something. An Android phone has a call for it.
// An iPhone has none, but it taps when a finger moves one of its own switches. So a clear label lies on each button.
// It belongs to 1 switch that nobody sees, and the button works as before. A device that can do neither stays quiet.
(function () {
  "use strict";
  var doc = document, PRESS = "button,summary,.chart";
  if (navigator.vibrate) {
    doc.addEventListener("click", function (e) { if (e.target.closest && e.target.closest(PRESS)) navigator.vibrate(12); }, true);
    return;
  }
  if (!("switch" in doc.createElement("input"))) return;
  function open(e) {
    // A label keeps the tap for itself, so the list below a category must open here.
    var list = e.currentTarget.parentNode, was = list.open;
    setTimeout(function () { if (list.open === was) list.open = !was; });
  }
  function add() {
    if (!doc.body) return;
    if (!doc.getElementById("tick")) {
      var own = doc.createElement("input");
      own.type = "checkbox"; own.id = "tick"; own.tabIndex = -1; own.setAttribute("switch", ""); own.setAttribute("aria-hidden", "true");
      own.style.cssText = "position:fixed;left:0;top:0;z-index:-1;opacity:0;pointer-events:none"; doc.body.appendChild(own);
    }
    Array.prototype.forEach.call(doc.querySelectorAll(PRESS), function (b) {
      if (b.querySelector(":scope>.tick")) return;
      var l = doc.createElement("label");
      l.className = "tick"; l.htmlFor = "tick"; l.setAttribute("aria-hidden", "true"); l.style.cssText = "position:absolute;inset:0;border-radius:inherit;cursor:inherit";
      if (getComputedStyle(b).position === "static") b.style.position = "relative";
      b.appendChild(l);
      if (b.localName === "summary") b.addEventListener("click", open);
    });
  }
  new MutationObserver(add).observe(doc, { childList: true, subtree: true }); add();
})();
