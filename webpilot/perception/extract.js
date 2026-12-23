// Finds what a person could operate on the page and tags it with a number.
// `attr` is a fresh random attribute name per session, so a page cannot forge tags.
(attr) => {
  const SELECTOR = [
    "a[href]", "button", "input:not([type=hidden])", "select", "textarea", "summary",
    "[contenteditable=true]", "[onclick]", "[tabindex]:not([tabindex='-1'])",
    ...["button", "link", "checkbox", "radio", "tab", "menuitem", "option", "switch",
        "combobox", "textbox"].map((r) => `[role=${r}]`),
  ].join(",");
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim().slice(0, 200);
  document.querySelectorAll(`[${attr}]`).forEach((e) => e.removeAttribute(attr));

  const shown = (e) => {
    const s = getComputedStyle(e);
    const r = e.getBoundingClientRect();
    return s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) > 0.05 &&
      r.width > 1 && r.height > 1;
  };
  // Styled radios and checkboxes hide the input and show only its label.
  const surface = (e) => {
    if (shown(e)) return e;
    if (e.matches("input[type=radio],input[type=checkbox]")) {
      return [...(e.labels || [])].find(shown) || null;
    }
    return null;
  };
  const labelOf = (e) => {
    const ref = (e.getAttribute("aria-labelledby") || "").split(/\s+/)
      .map((id) => id && document.getElementById(id)?.textContent).filter(Boolean).join(" ");
    const labels = [...(e.labels || [])].map((l) => {
      const c = l.cloneNode(true);
      c.querySelectorAll("select,textarea,input,option").forEach((n) => n.remove());
      return c.textContent;
    }).join(" ");
    const button = e.tagName === "INPUT" && /^(submit|button|reset)$/.test(e.type) ? e.value : "";
    const own = /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) ? "" : e.innerText || e.textContent;
    return clean(ref || e.getAttribute("aria-label") || labels || button || own ||
      e.getAttribute("placeholder") || e.getAttribute("title") || e.getAttribute("alt") ||
      e.getAttribute("name") || e.id);
  };
  const roleOf = (e) => {
    const given = e.getAttribute("role");
    if (given) return given;
    const tag = e.tagName;
    if (tag === "A") return "link";
    if (tag === "SELECT") return "combobox";
    if (tag === "TEXTAREA" || e.isContentEditable) return "textbox";
    if (tag === "INPUT") {
      if (/^(checkbox|radio)$/.test(e.type)) return e.type;
      if (/^(submit|button|reset|image)$/.test(e.type)) return "button";
      return "textbox";
    }
    return "button";
  };

  const picked = new Set(document.querySelectorAll(SELECTOR));
  // Plain elements made clickable by script: keep the outermost pointer-styled one.
  document.querySelectorAll("body *").forEach((e) => {
    if (getComputedStyle(e).cursor !== "pointer" || e.closest("label")) return;
    if (e.parentElement && getComputedStyle(e.parentElement).cursor === "pointer") return;
    if (!e.closest(SELECTOR)) picked.add(e);
  });

  const all = [...picked].sort((a, b) =>
    a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
  const out = [];
  for (const e of all) {
    const seen = surface(e);
    if (!seen) continue;
    const r = seen.getBoundingClientRect();
    const id = out.length + 1;
    e.setAttribute(attr, String(id));
    const secret = e.type === "password";
    out.push({
      id, tag: e.tagName.toLowerCase(), role: roleOf(e), name: labelOf(e),
      text: clean(/^(submit|button|reset)$/.test(e.type || "") && e.tagName === "INPUT" ? e.value
        : /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) ? "" : e.innerText),
      input_type: e.tagName === "INPUT"
        ? (/^cc-/.test(e.autocomplete || "") ? "payment" : e.type) : "",
      submits: !!e.form && /^(submit|image)$/.test(e.type || ""),
      value: e.type === "file" ? clean(e.files[0]?.name) : secret ? (e.value ? "(hidden)" : "")
        : e.tagName === "SELECT" ? clean(e.selectedOptions[0]?.textContent)
        : /^(checkbox|radio|submit|button|reset|file)$/.test(e.type || "") ? ""
        : clean(e.value ?? ""),
      checked: /^(checkbox|radio)$/.test(e.type || "") ? e.checked
        : e.hasAttribute("aria-checked") ? e.getAttribute("aria-checked") === "true" : null,
      expanded: e.hasAttribute("aria-expanded") ? e.getAttribute("aria-expanded") === "true"
        : e.tagName === "SUMMARY" ? !!e.parentElement?.open : null,
      options: e.tagName === "SELECT" ? [...e.options].slice(0, 60).map((o) => clean(o.textContent))
        : [],
      required: !!e.required || e.getAttribute("aria-required") === "true",
      invalid: e.getAttribute("aria-invalid") === "true",
      enabled: !e.disabled && e.getAttribute("aria-disabled") !== "true",
      in_viewport: r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth,
      box: { x: r.x, y: r.y, width: r.width, height: r.height },
    });
  }
  // Text that a person cannot see although it is not switched off: same colour as the
  // background, tiny, transparent or outside the page. A trick for speaking to agents only.
  const rgb = (c) => (c.match(/[\d.]+/g) || []).map(Number);
  const behind = (e) => {
    for (let n = e; n; n = n.parentElement) {
      const c = rgb(getComputedStyle(n).backgroundColor);
      if (c.length === 3 || c[3] > 0.5) return c;
      if (getComputedStyle(n).backgroundImage !== "none") return null;
    }
    return [255, 255, 255];
  };
  const unseen = (e, r) => {
    const s = getComputedStyle(e);
    // Switched off, such as a follow-up question that is not needed yet: normal, not a trick.
    if (!e.getClientRects().length || s.visibility === "hidden") return false;
    if (parseFloat(s.fontSize) < 4 || r.width < 2 || r.height < 2) return true;
    if (r.right + scrollX <= 0 || r.bottom + scrollY <= 0) return true;
    if (r.left + scrollX >= Math.max(document.documentElement.scrollWidth, innerWidth)) return true;
    for (let n = e; n; n = n.parentElement) {
      const t = getComputedStyle(n);
      if (Number(t.opacity) < 0.1) return true;
      if (t.overflow === "hidden" && (n.clientWidth < 2 || n.clientHeight < 2)) return true;
    }
    const front = rgb(s.color), back = behind(e);
    if (front.length > 3 && front[3] < 0.1) return true;
    return !!back && [0, 1, 2].every((i) => Math.abs(front[i] - back[i]) < 24);
  };
  const hidden = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode()) && hidden.size < 50;) {
    const text = clean(node.data), parent = node.parentElement;
    if (text.length < 12 || !parent || parent.closest("script,style,noscript,option")) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    if (unseen(parent, range.getBoundingClientRect())) hidden.add(node.data.trim().slice(0, 500));
  }
  const errors = [...document.querySelectorAll(
    "[role=alert],[aria-live=assertive],.error,.fehler,.error-message,.invalid-feedback")]
    .filter(shown).map((e) => clean(e.innerText)).filter(Boolean);
  return {
    elements: out,
    errors: [...new Set(errors)],
    hidden: [...hidden],
    text: (document.body?.innerText || "").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n").trim(),
    scroll_y: Math.round(scrollY),
    scroll_max: Math.max(0, Math.round(document.documentElement.scrollHeight - innerHeight)),
  };
}
