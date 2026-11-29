/**
 * Observation Engine — dynamic webpage extraction for the Voice Browser Agent.
 *
 * Adapted from kiki-group/kiki-oss (MIT) commit bfb415f.
 * Original: extension/content/accessibility-tree.js
 * Changes:
 *   - Renamed namespace from __kiki.tree to __vba.observation
 *   - Replaced SKIP_HOST_ID 'kiki-host' with 'vba-host'
 *   - Added observation ID generation (monotonic counter)
 *   - Added disabled/hidden/readonly state extraction
 *   - Added contenteditable element detection
 *   - Password values always masked (never exposed)
 *   - Added structured JSON output alongside compact text
 *   - Removed reading-mode constants (not needed in Phase 2)
 *
 * License: MIT — Copyright (c) 2025-2026 Kiki Contributors
 */

(function () {
  'use strict';

  /* ── Selectors for interactive elements ── */

  const INTERACTIVE_SELECTORS = [
    'a[href]',
    'button',
    'input:not([type="hidden"])',
    'textarea',
    'select',
    '[role="button"]',
    '[role="link"]',
    '[role="checkbox"]',
    '[role="radio"]',
    '[role="tab"]',
    '[role="menuitem"]',
    '[role="menuitemcheckbox"]',
    '[role="menuitemradio"]',
    '[role="option"]',
    '[role="switch"]',
    '[role="combobox"]',
    '[role="searchbox"]',
    '[role="textbox"]',
    '[role="slider"]',
    '[role="spinbutton"]',
    '[role="treeitem"]',
    '[contenteditable="true"]',
    '[onclick]',
    '[tabindex]:not([tabindex="-1"])',
    'summary',
    'details',
  ];

  /* ── Constants ── */

  const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'SVG', 'META', 'LINK', 'BR', 'HR']);
  const SKIP_HOST_ID = 'vba-host';
  const MAX_INTERACTIVE = 400;
  const MAX_LABEL_LENGTH = 120;
  const MAX_VISIBLE_TEXT = 5000;

  /* ── State ── */

  /** Maps element ref → DOM element for the current observation. */
  let elementMap = new Map();

  /** Monotonic observation counter. */
  let observationCounter = 0;

  /** ID of the most recent observation. */
  let currentObservationId = null;

  /** Most recent extracted element descriptors (up to MAX_INTERACTIVE). */
  let lastElements = [];

  /* ── Public API ── */

  /**
   * Returns the DOM element for a given ref number, or null.
   * @param {number} ref
   * @returns {HTMLElement|null}
   */
  function getElementByRef(ref) {
    return elementMap.get(ref) || null;
  }

  /** Returns the full element map (ref → HTMLElement). */
  function getElementMap() {
    return elementMap;
  }

  /** Returns the current observation ID. */
  function getObservationId() {
    return currentObservationId;
  }

  /**
   * Extracts a structured snapshot of the current page.
   * Returns { observationId, compact, structured } where:
   *   - observationId: unique string for staleness detection
   *   - compact: LLM-friendly text representation
   *   - structured: JSON-serialisable object
   */
  function extractSnapshot() {
    observationCounter++;
    currentObservationId = 'obs-' + observationCounter + '-' + Date.now();
    elementMap = new Map();

    const elements = collectInteractiveElements(MAX_INTERACTIVE);
    lastElements = elements;
    const dialogs = collectDialogs();
    const headings = collectHeadings();
    const landmarks = collectLandmarks();
    const notifications = collectNotifications();
    const visibleText = collectVisibleText(MAX_VISIBLE_TEXT);
    const focusedRef = findFocusedRef(elements);
    const scrollInfo = getScrollInfo();

    const pageInfo = {
      title: document.title,
      url: location.href,
      scrollTop: scrollInfo.scrollTop,
      scrollHeight: scrollInfo.scrollHeight,
      viewportHeight: scrollInfo.viewportHeight,
      scrollPercent: scrollInfo.scrollPercent,
    };

    const compact = buildCompactSnapshot(
      pageInfo, dialogs, headings, landmarks, notifications,
      elements, visibleText, focusedRef, 2000
    );

    const structured = {
      observationId: currentObservationId,
      page: pageInfo,
      focusedRef,
      dialogs,
      headings,
      landmarks,
      notifications,
      elements,
      visibleTextExcerpt: visibleText.slice(0, 2000),
    };

    return { observationId: currentObservationId, compact, structured };
  }

  /* ── Scroll info ── */

  function getScrollInfo() {
    const scrollTop = window.scrollY || document.documentElement.scrollTop || 0;
    const scrollHeight = Math.max(
      document.body.scrollHeight,
      document.documentElement.scrollHeight,
      document.body.offsetHeight,
      document.documentElement.offsetHeight
    );
    const viewportHeight = window.innerHeight;
    const maxScroll = scrollHeight - viewportHeight;
    const scrollPercent = maxScroll > 0 ? Math.round((scrollTop / maxScroll) * 100) : 0;
    return { scrollTop: Math.round(scrollTop), scrollHeight, viewportHeight, scrollPercent };
  }

  /* ── Headings ── */

  function collectHeadings() {
    const headings = [];
    for (const el of document.querySelectorAll('h1, h2, h3, h4, h5, h6')) {
      if (!isVisible(el)) continue;
      const text = el.textContent?.trim().replace(/\s+/g, ' ').slice(0, 100);
      if (!text) continue;
      headings.push({ level: parseInt(el.tagName[1]), text });
      if (headings.length >= 30) break;
    }
    return headings;
  }

  /* ── Landmarks ── */

  function collectLandmarks() {
    const landmarks = [];
    const sels = [
      'nav', 'main', 'aside', 'header', 'footer',
      '[role="navigation"]', '[role="main"]', '[role="complementary"]',
      '[role="banner"]', '[role="contentinfo"]', '[role="search"]',
      '[role="form"]', '[role="region"]',
    ];
    for (const sel of sels) {
      for (const el of document.querySelectorAll(sel)) {
        if (!isVisible(el)) continue;
        const label = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || '';
        const role = el.getAttribute('role') || el.tagName.toLowerCase();
        landmarks.push({ role, label: label.slice(0, 60) });
        if (landmarks.length >= 20) return landmarks;
      }
    }
    return landmarks;
  }

  /* ── Notifications / alerts ── */

  function collectNotifications() {
    const notes = [];
    const sels = [
      '[role="alert"]', '[role="alertdialog"]', '[role="status"]',
      '[role="log"]', '.toast', '.notification', '.snackbar',
      '[aria-live="polite"]', '[aria-live="assertive"]',
    ];
    const seen = new Set();
    for (const sel of sels) {
      try {
        for (const el of document.querySelectorAll(sel)) {
          if (seen.has(el) || !isVisible(el)) continue;
          seen.add(el);
          const text = el.textContent?.trim().replace(/\s+/g, ' ').slice(0, 150);
          if (text && text.length > 3) {
            notes.push(text);
            if (notes.length >= 5) return notes;
          }
        }
      } catch { /* invalid selector on some pages */ }
    }
    return notes;
  }

  /* ── Interactive element collection ── */

  function collectInteractiveElements(maxCount) {
    const selector = INTERACTIVE_SELECTORS.join(',');
    const candidates = document.querySelectorAll(selector);
    const elements = [];
    let ref = 1;

    for (const el of candidates) {
      if (ref > maxCount) break;
      if (!isActionable(el)) continue;
      const info = describeElement(el, ref);
      if (!info) continue;
      elementMap.set(ref, el);
      elements.push(info);
      ref++;
    }
    return elements;
  }

  /** Returns true if the element is interactive and visible. */
  function isActionable(el) {
    if (el.closest('#' + SKIP_HOST_ID)) return false;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    if (el.getAttribute('aria-hidden') === 'true') return false;
    if (el.offsetParent === null && style.position !== 'fixed' && style.position !== 'sticky' && el.getClientRects().length === 0) return false;
    // Disabled elements are still collected (with disabled=true) so the agent
    // knows they exist and can avoid clicking them.
    return true;
  }

  function isVisible(el) {
    if (el.closest('#' + SKIP_HOST_ID)) return false;
    if (el.offsetParent === null && getComputedStyle(el).position !== 'fixed') return false;
    const style = getComputedStyle(el);
    return style.display !== 'none' && style.visibility !== 'hidden';
  }

  function isInViewport(el) {
    const rect = el.getBoundingClientRect();
    return rect.top < window.innerHeight && rect.bottom > 0 &&
           rect.left < window.innerWidth && rect.right > 0;
  }

  /**
   * Builds a descriptor object for a single interactive element.
   * Password values are always masked — never exposed.
   */
  function describeElement(el, ref) {
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || inferRole(el);
    const label = computeLabel(el);
    if (!label && !role) return null;

    const info = { ref, tag, role };
    if (label) info.label = label.slice(0, MAX_LABEL_LENGTH);

    // State flags
    if (el.disabled) info.disabled = true;
    if (el.readOnly) info.readonly = true;
    if (el.hidden) info.hidden = true;

    if (tag === 'input') {
      info.inputType = el.type || 'text';
      if (el.placeholder) info.placeholder = el.placeholder.slice(0, 80);
      // SAFETY: never expose password values
      if (el.type === 'password') {
        info.value = el.value ? '••••••' : '';
      } else if (el.value) {
        info.value = el.value.slice(0, 80);
      }
      if (el.type === 'checkbox' || el.type === 'radio') {
        info.checked = el.checked;
      }
      if (el.required) info.required = true;
    }

    if (tag === 'textarea') {
      if (el.placeholder) info.placeholder = el.placeholder.slice(0, 80);
      if (el.value) info.value = el.value.slice(0, 120);
      if (el.required) info.required = true;
    }

    if (tag === 'select') {
      const selected = el.options[el.selectedIndex];
      if (selected) info.selectedOption = selected.textContent.trim().slice(0, 60);
      info.options = Array.from(el.options).slice(0, 20).map(o => o.textContent.trim().slice(0, 50));
      if (el.required) info.required = true;
    }

    if (el.contentEditable === 'true') {
      info.contentEditable = true;
      info.value = (el.textContent || '').slice(0, 120);
    }

    if (tag === 'a' && el.href) {
      try {
        const url = new URL(el.href);
        info.href = url.origin !== location.origin
          ? el.href.slice(0, 100)
          : url.pathname.slice(0, 80);
      } catch { /* invalid URL */ }
    }

    // ARIA state attributes
    if (el.getAttribute('aria-expanded')) info.expanded = el.getAttribute('aria-expanded') === 'true';
    if (el.getAttribute('aria-pressed')) info.pressed = el.getAttribute('aria-pressed') === 'true';
    if (el.getAttribute('aria-selected')) info.selected = el.getAttribute('aria-selected') === 'true';
    if (el.getAttribute('aria-haspopup')) info.hasPopup = true;
    if (el.getAttribute('aria-controls')) info.controls = el.getAttribute('aria-controls').slice(0, 40);

    info.inViewport = isInViewport(el);

    const context = getElementContext(el);
    if (context) info.context = context;

    return info;
  }

  /* ── Element context ── */

  function getElementContext(el) {
    const parts = [];
    const form = el.closest('form');
    if (form) {
      const fl = form.getAttribute('aria-label') || form.getAttribute('name') || form.id || '';
      if (fl) parts.push('form:' + fl.slice(0, 40));
    }
    const landmark = el.closest('nav, main, aside, header, footer, [role="navigation"], [role="main"], [role="complementary"], [role="banner"], [role="contentinfo"], [role="search"]');
    if (landmark) {
      const lRole = landmark.getAttribute('role') || landmark.tagName.toLowerCase();
      const lLabel = landmark.getAttribute('aria-label') || '';
      parts.push(lLabel ? lRole + ':' + lLabel.slice(0, 30) : lRole);
    }
    const section = el.closest('section, [role="region"]');
    if (section) {
      const sLabel = section.getAttribute('aria-label') || section.getAttribute('aria-labelledby') || '';
      if (sLabel) parts.push('section:' + sLabel.slice(0, 30));
    }
    const ch = findClosestHeading(el);
    if (ch) parts.push('under:"' + ch.slice(0, 40) + '"');
    return parts.length > 0 ? parts.join(', ') : null;
  }

  function findClosestHeading(el) {
    let node = el.previousElementSibling;
    for (let i = 0; i < 5 && node; i++) {
      if (/^H[1-6]$/.test(node.tagName)) {
        return node.textContent?.trim().replace(/\s+/g, ' ').slice(0, 50);
      }
      node = node.previousElementSibling;
    }
    let parent = el.parentElement;
    for (let i = 0; i < 5 && parent && parent !== document.body; i++) {
      let sibling = parent.previousElementSibling;
      for (let j = 0; j < 3 && sibling; j++) {
        if (/^H[1-6]$/.test(sibling.tagName)) {
          return sibling.textContent?.trim().replace(/\s+/g, ' ').slice(0, 50);
        }
        sibling = sibling.previousElementSibling;
      }
      parent = parent.parentElement;
    }
    return null;
  }

  function findFocusedRef(elements) {
    const active = document.activeElement;
    if (!active || active === document.body) return null;
    for (const el of elements) {
      if (elementMap.get(el.ref) === active) return el.ref;
    }
    return null;
  }

  /* ── Role inference ── */

  function inferRole(el) {
    const tag = el.tagName.toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'button') return 'button';
    if (tag === 'input') {
      const t = el.type?.toLowerCase();
      if (t === 'checkbox') return 'checkbox';
      if (t === 'radio') return 'radio';
      if (t === 'submit') return 'button';
      if (t === 'search') return 'searchbox';
      if (t === 'number') return 'spinbutton';
      if (t === 'range') return 'slider';
      return 'textbox';
    }
    if (tag === 'textarea') return 'textbox';
    if (tag === 'select') return 'combobox';
    if (tag === 'summary') return 'button';
    if (el.contentEditable === 'true') return 'textbox';
    return null;
  }

  /* ── Label computation ── */

  function computeLabel(el) {
    const ariaLabel = el.getAttribute('aria-label');
    if (ariaLabel) return ariaLabel.trim();

    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      const parts = labelledBy.split(/\s+/)
        .map(id => document.getElementById(id)?.textContent?.trim())
        .filter(Boolean);
      if (parts.length) return parts.join(' ');
    }

    if (el.id) {
      const assoc = document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      if (assoc) return assoc.textContent.trim();
    }

    const parentLabel = el.closest('label');
    if (parentLabel) {
      const lt = getDirectText(parentLabel);
      if (lt) return lt;
    }

    const text = getDirectText(el);
    if (text) return text;

    if (el.title) return el.title.trim();
    if (el.alt) return el.alt.trim();
    if (el.placeholder) return el.placeholder.trim();
    if (el.name) return el.name;
    if (el.tagName === 'IMG' && el.src) return 'image';
    if (el.tagName === 'INPUT' && el.type) return el.type + ' input';
    return '';
  }

  const SKIP_TEXT_TAGS = new Set(['SVG', 'IMG']);

  function getDirectText(el) {
    let text = '';
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const parent = node.parentElement;
        if (!parent) return NodeFilter.FILTER_REJECT;
        if (SKIP_TEXT_TAGS.has(parent.tagName)) return NodeFilter.FILTER_REJECT;
        if (parent.getAttribute('aria-hidden') === 'true') return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    let node;
    while ((node = walker.nextNode()) && text.length < MAX_LABEL_LENGTH) {
      text += node.textContent;
    }
    return text.trim().replace(/\s+/g, ' ').slice(0, MAX_LABEL_LENGTH) || '';
  }

  /* ── Dialogs ── */

  function collectDialogs() {
    const dialogs = [];
    for (const d of document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]')) {
      if (!isVisible(d)) continue;
      const title = d.querySelector('h1, h2, h3, h4, [role="heading"]')?.textContent?.trim().slice(0, 80) || '';
      const text = d.textContent?.trim().replace(/\s+/g, ' ').slice(0, 300);
      if (text) dialogs.push(title ? title + ': ' + text : text);
    }
    return dialogs;
  }

  /* ── Visible text ── */

  /**
   * Returns true only when el and all its ancestors up to <body> are visible
   * (not display:none and not visibility:hidden).
   *
   * Uses the same two-step check as isVisible() — offsetParent===null covers
   * display:none on any ancestor; getComputedStyle covers visibility:hidden.
   * Fixed-position elements have offsetParent===null but are genuinely visible,
   * so we special-case them.
   *
   * We intentionally do NOT reject elements that are merely offscreen (e.g.
   * off the viewport via overflow or transform) because those may contain
   * legitimate accessible content. Only CSS-hidden elements are excluded.
   */
  function isTextNodeVisible(node) {
    const el = node.parentElement;
    if (!el) return false;
    if (el.closest('#' + SKIP_HOST_ID)) return false;
    // offsetParent===null means display:none on el or an ancestor (unless fixed).
    if (el.offsetParent === null && getComputedStyle(el).position !== 'fixed') return false;
    // visibility:hidden is inherited — getComputedStyle gives the computed value.
    if (getComputedStyle(el).visibility === 'hidden') return false;
    // aria-hidden="true" on the element or an ancestor hides from AT and agent.
    if (el.closest('[aria-hidden="true"]')) return false;
    return true;
  }

  function collectVisibleText(maxLen) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        if (SKIP_TAGS.has(node.parentElement?.tagName)) return NodeFilter.FILTER_REJECT;
        const text = node.textContent.trim();
        if (!text) return NodeFilter.FILTER_REJECT;
        // Only accept text that is CSS-visible in the page.
        if (!isTextNodeVisible(node)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    let text = '';
    let node;
    while ((node = walker.nextNode()) && text.length < maxLen) {
      text += node.textContent.trim().replace(/\s+/g, ' ') + ' ';
    }
    return text.trim().slice(0, maxLen);
  }

  /* ── Compact text snapshot ── */

  function buildCompactSnapshot(page, dialogs, headings, landmarks, notifications, elements, visibleText, focusedRef, compactTextLimit) {
    let s = 'PAGE: ' + page.title + ' | ' + page.url + '\n';
    s += 'SCROLL: ' + page.scrollPercent + '% (' + page.scrollTop + '/' + page.scrollHeight + 'px, viewport=' + page.viewportHeight + 'px)\n';

    if (focusedRef) s += 'FOCUSED: [' + focusedRef + ']\n';

    if (dialogs.length) {
      s += '\nDIALOGS:\n';
      for (const d of dialogs) s += '  ' + d.slice(0, 200) + '\n';
    }
    if (notifications.length) {
      s += '\nNOTIFICATIONS:\n';
      for (const n of notifications) s += '  ' + n + '\n';
    }
    if (headings.length) {
      s += '\nPAGE STRUCTURE:\n';
      for (const h of headings) s += '  ' + '#'.repeat(h.level) + ' ' + h.text + '\n';
    }
    if (landmarks.length) {
      s += '\nLANDMARKS: ' + landmarks.map(l => l.label ? l.role + '(' + l.label + ')' : l.role).join(', ') + '\n';
    }

    s += '\nELEMENTS:\n';
    for (const el of elements) {
      let line = '[' + el.ref + '] ' + (el.role || el.tag);
      if (el.label) line += ': "' + el.label + '"';
      if (el.inputType && el.inputType !== 'text') line += ' (' + el.inputType + ')';
      if (el.value) line += ' val="' + el.value + '"';
      if (el.placeholder) line += ' placeholder="' + el.placeholder + '"';
      if (el.checked !== undefined) line += el.checked ? ' [checked]' : ' [unchecked]';
      if (el.expanded !== undefined) line += el.expanded ? ' [expanded]' : ' [collapsed]';
      if (el.hasPopup) line += ' [has-popup]';
      if (el.pressed !== undefined) line += el.pressed ? ' [pressed]' : ' [not-pressed]';
      if (el.selected !== undefined) line += el.selected ? ' [selected]' : '';
      if (el.selectedOption) line += ' selected="' + el.selectedOption + '"';
      if (el.required) line += ' [required]';
      if (el.disabled) line += ' [disabled]';
      if (el.readonly) line += ' [readonly]';
      if (el.href) line += ' href="' + el.href + '"';
      if (el.context) line += ' {' + el.context + '}';
      if (!el.inViewport) line += ' [offscreen]';
      s += line + '\n';
    }

    const excerpt = visibleText.slice(0, compactTextLimit || 3000);
    if (excerpt) s += '\nVISIBLE TEXT (excerpt):\n' + excerpt + '\n';

    return s;
  }

  /**
   * Targeted on-demand DOM discovery beyond MAX_INTERACTIVE.
   * Registers newly discovered actionable elements into elementMap with valid refs.
   */
  function discoverInteractiveElements(query, limit = 20, linksOnly = false) {
    const q = (query || '').trim().toLowerCase();
    const tokens = q.split(/\s+/).filter(Boolean);
    const results = [];
    const seenEls = new Set(elementMap.values());
    let nextRef = elementMap.size > 0 ? Math.max(...elementMap.keys()) + 1 : 1;

    const matchesTokens = (info) => {
      if (linksOnly && info.tag !== 'a' && info.role !== 'link') return false;
      if (!tokens.length) return true;
      const hay = [info.label, info.placeholder, info.href, info.role, info.tag, info.context]
        .filter(Boolean).join(' ').toLowerCase();
      return tokens.every(t => hay.includes(t));
    };

    for (const info of lastElements) {
      if (matchesTokens(info)) {
        results.push(info);
        if (results.length >= limit) return results;
      }
    }

    const candidates = document.querySelectorAll(INTERACTIVE_SELECTORS.join(','));
    for (const el of candidates) {
      if (seenEls.has(el)) continue;
      if (!isActionable(el)) continue;
      const info = describeElement(el, nextRef);
      if (!info) continue;
      if (matchesTokens(info)) {
        elementMap.set(nextRef, el);
        lastElements.push(info);
        seenEls.add(el);
        results.push(info);
        nextRef++;
        if (results.length >= limit) break;
      }
    }
    return results;
  }

  /* ── Export to VBA namespace ── */

  window.__vba = window.__vba || {};
  window.__vba.observation = {
    extractSnapshot,
    getElementByRef,
    getElementMap,
    getObservationId,
    getLastElements: () => lastElements,
    collectVisibleText,
    discoverInteractiveElements,
  };
})();
