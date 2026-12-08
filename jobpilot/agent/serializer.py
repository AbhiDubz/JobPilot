"""Page serializer: the live page as the model is allowed to see it.

Walks interactive elements only and emits a compact, labeled view. Every
element gets a stable ``ref`` (``e1``, ``e2``…) written onto the DOM node as a
``data-jp-ref`` attribute, so the same control keeps the same ref across
snapshots within a page's lifetime. Server-side, a ref resolves to a locator
on that attribute — the model never sees or writes a CSS selector, which
closes the action space: it can only name targets we just showed it.

Label association order (per element kind) is the part that decides whether
the agent puts a phone number in the "Why this company?" box:

    1. <label for=id>              4. placeholder
    2. wrapping <label>            5. fieldset <legend>
    3. aria-label / labelledby     6. nearest preceding text

Buttons and links prefer their own visible text. Hidden elements are skipped
— except file inputs, which ATS forms hide behind styled buttons as a rule.
"""
from __future__ import annotations

import hashlib
import json
from typing import List, Optional

from pydantic import BaseModel

_SERIALIZE_JS = r"""
() => {
  const INTERACTIVE = [
    'input', 'select', 'textarea', 'button', 'a[href]',
    '[role=button]', '[role=combobox]', '[role=listbox]', '[role=option]',
    '[role=checkbox]', '[role=radio]', '[role=menuitem]', '[role=textbox]',
    '[role=searchbox]', '[contenteditable=""]', '[contenteditable=true]',
  ].join(',');

  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const text = (el) => clean(el.innerText || el.textContent).slice(0, 160);

  if (!window.__jpRefCounter) window.__jpRefCounter = 0;

  const visible = (el) => {
    if (el.type === 'hidden') return false;
    if (el.closest('[aria-hidden="true"]')) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden') return false;
    if (el.getClientRects().length > 0) return true;
    // ATS forms hide file inputs behind styled buttons; keep them.
    return el.tagName === 'INPUT' && el.type === 'file';
  };

  const precedingText = (start, depths) => {
    let node = start;
    for (let depth = 0; depth < depths && node; depth++) {
      let sib = node.previousElementSibling;
      let hops = 0;
      while (sib && hops < 4) {
        if (!sib.matches(INTERACTIVE) && !sib.querySelector(INTERACTIVE)) {
          const raw = clean(sib.innerText || sib.textContent);
          if (raw.length >= 2 && raw.length <= 120) return raw;
        }
        sib = sib.previousElementSibling; hops++;
      }
      node = node.parentElement;
    }
    return '';
  };

  const labelOf = (el) => {
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || '';
    // Radio/checkbox: the wrapping label's text IS the option (never strip
    // the value — for these, the value is the text). Prefix the group's
    // question so "Yes" becomes "Yes — Are you authorized to work...".
    if (tag === 'input' && (el.type === 'radio' || el.type === 'checkbox')) {
      const wrap = el.closest('label');
      const own = (wrap ? text(wrap) : '') || clean(el.value || '');
      // Hunt for the group's question only when this is genuinely part of
      // a group (list/fieldset/radiogroup) — a standalone checkbox's label
      // speaks for itself, and walking further grabs unrelated headings.
      const group = el.closest(
        'ul, ol, fieldset, [role=radiogroup], [role=group]');
      let q = '';
      if (group) {
        const lg = group.querySelector('legend');
        q = lg ? text(lg) : precedingText(group, 2);
      }
      if (q && own && q !== own) return own + ' — ' + q;
      if (own) return own;
    }
    // Buttons, links, options: their own text is the label.
    if (tag === 'button' || tag === 'a' ||
        ['button', 'option', 'menuitem'].includes(role)) {
      const own = text(el);
      if (own) return own;
    }
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) return text(l);
    }
    const wrap = el.closest('label');
    if (wrap) return clean(text(wrap).replace(clean(el.value || ''), ''));
    const aria = el.getAttribute('aria-label');
    if (aria) return clean(aria).slice(0, 160);
    const lb = el.getAttribute('aria-labelledby');
    if (lb) {
      const t = lb.split(/\s+/)
        .map(id => { const n = document.getElementById(id); return n ? text(n) : ''; })
        .join(' ');
      if (clean(t)) return clean(t).slice(0, 160);
    }
    if (el.placeholder) return clean(el.placeholder);
    const fs = el.closest('fieldset');
    if (fs) {
      const lg = fs.querySelector('legend');
      if (lg && text(lg)) return text(lg);
    }
    // Nearest preceding text: previous siblings, then up to 4 ancestors.
    const t = precedingText(el, 4);
    if (t) return t;
    if (el.name) return clean(String(el.name).replace(/[\[\]_-]+/g, ' '));
    return '';
  };

  const out = [];
  const seen = new Set();
  for (const el of document.querySelectorAll(INTERACTIVE)) {
    if (seen.has(el) || !visible(el)) continue;
    seen.add(el);
    if (!el.dataset.jpRef) el.dataset.jpRef = 'e' + (++window.__jpRefCounter);

    const tag = el.tagName.toLowerCase();
    const item = {
      ref: el.dataset.jpRef,
      tag: tag,
      type: (el.getAttribute('type') || '').toLowerCase() || null,
      role: el.getAttribute('role') || null,
      label: labelOf(el).slice(0, 160),
      required: !!(el.required || el.getAttribute('aria-required') === 'true'),
      disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
      value: null, options: null, checked: null,
      contenteditable: el.isContentEditable || null,
      expanded: el.getAttribute('aria-expanded') || null,
    };

    if (tag === 'input' && (el.type === 'checkbox' || el.type === 'radio')) {
      item.checked = el.checked;
    } else if (tag === 'select') {
      item.value = el.selectedOptions.length ? clean(el.selectedOptions[0].text) : '';
      item.options = Array.from(el.options).slice(0, 60).map(o => ({
        value: o.value, text: clean(o.text).slice(0, 80),
      }));
    } else if (tag === 'input' || tag === 'textarea') {
      item.value = (el.value || '').slice(0, 200);
    } else if (el.isContentEditable) {
      item.value = text(el).slice(0, 200);
    }
    if (el.getAttribute('aria-selected') === 'true') item.checked = true;
    out.push(item);
  }

  const rank = (it) => {
    if (it.tag === 'input' || it.tag === 'textarea' || it.tag === 'select') return 0;
    if (it.tag === 'button' || it.role === 'button' || it.role === 'combobox'
        || it.contenteditable) return 1;
    if (it.role === 'option' || it.role === 'menuitem') return 3;
    if (it.tag === 'a') return 4;
    return 2;
  };
  out.forEach((it, i) => { it._i = i; });
  out.sort((a, b) => rank(a) - rank(b) || a._i - b._i);
  let optionCount = 0;
  const MAX_OPTIONS = 40;
  const pruned = out.filter(it => {
    if (it.role === 'option') { optionCount++; return optionCount <= MAX_OPTIONS; }
    return true;
  });
  pruned.forEach(it => { delete it._i; });

  const captcha = !!document.querySelector(
    'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"],' +
    ' .g-recaptcha, .h-captcha, [data-sitekey]'
  );
  return { title: clean(document.title), elements: pruned, captcha: captcha,
           options_total: optionCount };
}
"""


class PageSnapshot(BaseModel):
    url: str
    title: str
    elements: List[dict]
    captcha: bool = False
    options_total: int = 0

    @property
    def hash(self) -> str:
        """Content hash — cheap 'did anything change' between steps."""
        basis = json.dumps(
            [self.url] + [
                [e.get("ref"), e.get("value"), e.get("checked"),
                 e.get("expanded"), e.get("disabled")]
                for e in self.elements
            ],
            sort_keys=True,
        )
        return hashlib.sha1(basis.encode("utf-8")).hexdigest()

    def element(self, ref: str) -> Optional[dict]:
        for el in self.elements:
            if el["ref"] == ref:
                return el
        return None

    def to_prompt(self, max_elements: int = 250) -> str:
        """Compact one-line-per-element rendering for the model."""
        lines = [f"PAGE: {self.title}", f"URL: {self.url}",
                 "(snapshot covers the ENTIRE page — scrolling reveals "
                 "nothing new)"]
        if self.captcha:
            lines.append("NOTE: a CAPTCHA is present on this page.")
        if self.options_total > 40:
            lines.append(
                f"NOTE: an open dropdown has {self.options_total} options; "
                "only 40 are listed. Fill the combobox input with your value "
                "to filter the list, then click the matching option.")
        for el in self.elements[:max_elements]:
            kind = el["tag"]
            if el.get("type"):
                kind += f"[{el['type']}]"
            elif el.get("role"):
                kind += f"[{el['role']}]"
            bits = [el["ref"], kind, json.dumps(el.get("label") or "")]
            if el.get("required"):
                bits.append("required")
            if el.get("disabled"):
                bits.append("disabled")
            if el.get("checked") is not None:
                bits.append(f"checked={str(el['checked']).lower()}")
            if el.get("value") not in (None, ""):
                bits.append(f"value={json.dumps(el['value'][:80])}")
            if el.get("expanded") is not None:
                bits.append(f"expanded={el['expanded']}")
            if el.get("options"):
                opts = " | ".join(o["text"] for o in el["options"][:25] if o["text"])
                bits.append(f"options=[{opts}]")
            lines.append("  ".join(bits))
        if len(self.elements) > max_elements:
            lines.append(f"... {len(self.elements) - max_elements} more elements")
        return "\n".join(lines)


def serialize(page) -> PageSnapshot:
    """Snapshot a Playwright page's interactive surface."""
    data = page.evaluate(_SERIALIZE_JS)
    return PageSnapshot(
        url=page.url,
        title=data["title"],
        elements=data["elements"],
        captcha=data["captcha"],
        options_total=data.get("options_total", 0),
    )


def locator_for(page, ref: str):
    """Resolve a ref back to the live element. Server-side only."""
    return page.locator(f'[data-jp-ref="{ref}"]').first
