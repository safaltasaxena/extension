/**
 * Action executors — DOM interaction primitives for the Voice Browser Agent.
 *
 * Adapted from kiki-group/kiki-oss (MIT) commit bfb415f.
 * Original: extension/content/action-executors.js
 * Changes:
 *   - Renamed namespace from __kiki.executors to __vba.executors
 *   - References __vba.observation instead of __kiki.tree
 *   - Removed hover, focus, back, forward, wait, wait_for executors (not in
 *     the Phase 2 action contract — can be added later)
 *   - Added executeCheck / executeUncheck for explicit checkbox/radio control
 *   - Added executeExtract for reading element text/value
 *   - navigate blocks javascript:/data:/vbscript: schemes (from upstream)
 *   - highlightElement remains for visual feedback
 *
 * License: MIT — Copyright (c) 2025-2026 Kiki Contributors
 */

(function () {
  'use strict';

  const obs = () => window.__vba.observation;

  /* ── CLICK ── */

  function executeClick(target) {
    const el = resolveTarget(target);
    if (!el) return { ok: false, error: 'Element not found: ' + target };
    if (el.disabled) return { ok: false, error: 'Element is disabled' };

    highlightElement(el);
    scrollIntoViewIfNeeded(el);

    el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, composed: true }));
    el.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, composed: true }));
    el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, composed: true }));
    el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, composed: true }));
    el.click();

    const link = el.tagName === 'A' ? el : el.closest?.('a');
    const openNewTabUrl =
      link && link.target === '_blank' && link.href && /^https?:/i.test(link.href)
        ? link.href
        : null;

    return { ok: true, navigating: isNavigationElement(el), openNewTabUrl };
  }

  /* ── FILL (type text into input/textarea/contenteditable) ── */

  function executeFill(target, params) {
    const el = resolveTarget(target);
    if (!el) return { ok: false, error: 'Element not found: ' + target };
    if (el.disabled) return { ok: false, error: 'Element is disabled' };
    if (el.readOnly) return { ok: false, error: 'Element is read-only' };

    highlightElement(el);
    scrollIntoViewIfNeeded(el);
    el.focus();

    const text = params?.value ?? '';

    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {
      const proto = el.tagName === 'INPUT' ? HTMLInputElement.prototype : HTMLTextAreaElement.prototype;
      const nativeSetter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;

      // Clear existing value first
      if (nativeSetter) {
        nativeSetter.call(el, '');
      } else {
        el.value = '';
      }
      el.dispatchEvent(new Event('input', { bubbles: true }));

      // Set new value
      if (nativeSetter) {
        nativeSetter.call(el, text);
      } else {
        el.value = text;
      }
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    } else if (el.isContentEditable) {
      document.execCommand('selectAll', false, null);
      document.execCommand('insertText', false, text);
    } else {
      return { ok: false, error: 'Element does not accept text input' };
    }

    return { ok: true };
  }

  /* ── SELECT (dropdown option) ── */

  function executeSelect(target, params) {
    const el = resolveTarget(target);
    if (!el || el.tagName !== 'SELECT') return { ok: false, error: 'Select element not found: ' + target };
    if (el.disabled) return { ok: false, error: 'Element is disabled' };

    highlightElement(el);
    const value = params?.value;
    if (!value) return { ok: false, error: 'No value provided for select' };

    let matched = false;
    const lowerVal = value.toLowerCase();

    // Exact match first
    for (const opt of el.options) {
      if (opt.value === value || opt.textContent.trim().toLowerCase() === lowerVal) {
        el.value = opt.value;
        matched = true;
        break;
      }
    }

    // Partial match fallback
    if (!matched) {
      for (const opt of el.options) {
        if (opt.textContent.trim().toLowerCase().includes(lowerVal) ||
            opt.value.toLowerCase().includes(lowerVal)) {
          el.value = opt.value;
          matched = true;
          break;
        }
      }
    }

    if (!matched) return { ok: false, error: 'Option "' + value + '" not found' };

    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('input', { bubbles: true }));
    return { ok: true };
  }

  /* ── CHECK / UNCHECK ── */

  function executeCheck(target) {
    const el = resolveTarget(target);
    if (!el) return { ok: false, error: 'Element not found: ' + target };
    if (el.disabled) return { ok: false, error: 'Element is disabled' };
    if (el.type !== 'checkbox' && el.type !== 'radio') {
      return { ok: false, error: 'Element is not a checkbox or radio' };
    }
    if (!el.checked) {
      el.click();
    }
    return { ok: true };
  }

  function executeUncheck(target) {
    const el = resolveTarget(target);
    if (!el) return { ok: false, error: 'Element not found: ' + target };
    if (el.disabled) return { ok: false, error: 'Element is disabled' };
    if (el.type !== 'checkbox') {
      return { ok: false, error: 'Only checkboxes can be unchecked' };
    }
    if (el.checked) {
      el.click();
    }
    return { ok: true };
  }

  /* ── SCROLL ── */

  function executeScroll(_target, params) {
    const direction = params?.direction || 'down';
    const amount = params?.amount || 3;
    const px = amount * 100;

    if (amount >= 999) {
      window.scrollTo({
        top: direction === 'up' ? 0 : document.body.scrollHeight,
        behavior: 'smooth',
      });
    } else {
      const map = { up: [0, -px], down: [0, px], left: [-px, 0], right: [px, 0] };
      const [x, y] = map[direction] || [0, px];
      window.scrollBy({ left: x, top: y, behavior: 'smooth' });
    }
    return { ok: true };
  }

  /* ── PRESS_KEY ── */

  const KEY_CODE_MAP = {
    Enter: 'Enter', Tab: 'Tab', Escape: 'Escape', Backspace: 'Backspace',
    Delete: 'Delete', Space: ' ', ArrowUp: 'ArrowUp', ArrowDown: 'ArrowDown',
    ArrowLeft: 'ArrowLeft', ArrowRight: 'ArrowRight', Home: 'Home', End: 'End',
    PageUp: 'PageUp', PageDown: 'PageDown',
  };

  function keyToCode(key) {
    if (key === ' ' || key === 'Space') return 'Space';
    if (KEY_CODE_MAP[key]) return KEY_CODE_MAP[key];
    if (key.length === 1) return 'Key' + key.toUpperCase();
    return key;
  }

  function executePressKey(_target, params) {
    const key = params?.key || 'Enter';
    const target = document.activeElement || document.body;
    const modifiers = {
      ctrlKey: !!params?.ctrl, shiftKey: !!params?.shift,
      altKey: !!params?.alt, metaKey: !!params?.meta,
    };
    const opts = { key, code: keyToCode(key), bubbles: true, cancelable: true, ...modifiers };
    target.dispatchEvent(new KeyboardEvent('keydown', opts));
    target.dispatchEvent(new KeyboardEvent('keypress', opts));
    target.dispatchEvent(new KeyboardEvent('keyup', opts));

    if (key === 'Enter' && target.form) {
      try { target.form.requestSubmit(); } catch { target.form.submit(); }
      return { ok: true, navigating: !!target.form.action };
    }
    return { ok: true };
  }

  /* ── NAVIGATE ── */

  const BLOCKED_SCHEMES = /^(javascript|data|vbscript|blob):/i;

  function executeNavigate(_target, params) {
    const url = params?.url;
    if (!url) return { ok: false, error: 'No URL provided' };
    if (BLOCKED_SCHEMES.test(url.trim())) return { ok: false, error: 'Blocked URL scheme' };

    let resolved = url;
    if (!url.startsWith('http://') && !url.startsWith('https://')) {
      resolved = 'https://' + url;
    }
    window.location.href = resolved;
    return { ok: true, navigating: true };
  }

  /* ── EXTRACT ── */

  function executeExtract(target, params) {
    const el = resolveTarget(target);
    if (!el) return { ok: false, error: 'Element not found: ' + target };

    const result = { ok: true, data: {} };
    result.data.tag = el.tagName.toLowerCase();
    result.data.text = (el.textContent || '').trim().slice(0, 500);

    if (el.value !== undefined && el.type !== 'password') {
      result.data.value = el.value;
    }
    if (el.href) result.data.href = el.href;
    if (el.checked !== undefined) result.data.checked = el.checked;
    if (el.tagName === 'SELECT' && el.options[el.selectedIndex]) {
      result.data.selectedOption = el.options[el.selectedIndex].textContent.trim();
      result.data.selectedValue = el.value;
    }
    return result;
  }

  /* ── WAIT_FOR_STATE ── */

  function executeWaitForState(_target, params) {
    const selector = params?.selector;
    const text = params?.text;
    const timeout = Math.min(params?.timeout || 5000, 10000);

    if (!selector && !text) {
      return new Promise(resolve => setTimeout(() => resolve({ ok: true }), Math.min(timeout, 5000)));
    }

    return new Promise(resolve => {
      const deadline = Date.now() + timeout;
      function check() {
        if (selector) {
          try {
            const el = document.querySelector(selector);
            if (el && getComputedStyle(el).display !== 'none') {
              resolve({ ok: true });
              return;
            }
          } catch { /* invalid selector */ }
        }
        if (text && document.body.innerText.includes(text)) {
          resolve({ ok: true });
          return;
        }
        if (Date.now() >= deadline) {
          resolve({ ok: false, error: 'Timeout waiting for state' });
          return;
        }
        setTimeout(check, 300);
      }
      check();
    });
  }

  /* ── Target resolution ── */

  function resolveTarget(target) {
    if (target == null) return null;
    if (typeof target === 'number') return obs().getElementByRef(target);
    const str = String(target);
    const byRef = parseInt(str, 10);
    if (!isNaN(byRef) && String(byRef) === str.trim()) return obs().getElementByRef(byRef);
    // Do NOT resolve arbitrary CSS selectors — only ref IDs from observations
    return null;
  }

  /* ── Helpers ── */

  function scrollIntoViewIfNeeded(el) {
    const rect = el.getBoundingClientRect();
    if (rect.top < 0 || rect.bottom > window.innerHeight ||
        rect.left < 0 || rect.right > window.innerWidth) {
      el.scrollIntoView({ behavior: 'instant', block: 'center', inline: 'nearest' });
    }
  }

  function isNavigationElement(el) {
    if (el.tagName === 'A' && el.href && !el.href.startsWith('javascript:')) {
      return el.target !== '_blank';
    }
    if (el.type === 'submit' && el.form?.getAttribute('action')) return true;
    return false;
  }

  function highlightElement(el) {
    const prev = el.style.outline;
    const prevOff = el.style.outlineOffset;
    el.style.outline = '2px solid #4A90D9';
    el.style.outlineOffset = '2px';
    setTimeout(() => { el.style.outline = prev; el.style.outlineOffset = prevOff; }, 600);
  }

  /* ── On-demand discovery & reading tools (adapted from nanobrowser find/read) ── */

  function executeFindElements(_target, params) {
    const query = (params?.query || '').trim();
    const qLower = query.toLowerCase();
    const discovered = obs().discoverInteractiveElements
      ? obs().discoverInteractiveElements(query, 20, false)
      : (obs().getLastElements ? obs().getLastElements() : []);

    const matches = discovered.map(el => ({
      ref: el.ref,
      role: el.role || el.tag,
      label: el.label || '',
      href: el.href || undefined,
      context: el.context || undefined,
      inputType: el.inputType || undefined,
      options: el.options ? el.options.slice(0, 12) : undefined,
    }));

    // Also search headings/sections so non-interactive targets (e.g. FAQ, References) are surfaced.
    const headings = [];
    const tokens = qLower.split(/\s+/).filter(Boolean);
    for (const h of document.querySelectorAll('h1, h2, h3, h4, [role="heading"]')) {
      const txt = (h.textContent || '').trim().replace(/\s+/g, ' ');
      if (!txt) continue;
      if (!tokens.length || tokens.every(t => txt.toLowerCase().includes(t))) {
        headings.push({
          level: parseInt(h.tagName.slice(1), 10) || 2,
          text: txt.slice(0, 140),
          id: h.id || undefined,
        });
        if (headings.length >= 10) break;
      }
    }

    return { ok: true, data: { query, count: matches.length, matches, headings } };
  }

  function executeGetLinks(_target, params) {
    const query = (params?.query || '').trim();
    const discovered = obs().discoverInteractiveElements
      ? obs().discoverInteractiveElements(query, 30, true)
      : (obs().getLastElements ? obs().getLastElements().filter(e => e.tag === 'a' || e.role === 'link') : []);
    const links = discovered.slice(0, 30).map(el => ({
      ref: el.ref,
      label: el.label || '',
      href: el.href || '',
      context: el.context || undefined,
    }));
    return { ok: true, data: { query, count: links.length, links } };
  }

  function executeReadPage(_target, params) {
    const query = (params?.query || '').trim().toLowerCase();
    const fullText = obs().collectVisibleText ? obs().collectVisibleText(14000) : (document.body?.innerText || '').slice(0, 14000);
    let excerpt = fullText.slice(0, 4500);
    let truncated = fullText.length > 4500;
    if (query) {
      const idx = fullText.toLowerCase().indexOf(query);
      if (idx >= 0) {
        const start = Math.max(0, idx - 300);
        excerpt = fullText.slice(start, start + 4500);
        truncated = (start + 4500) < fullText.length;
      }
    }

    // Extract structured heading hierarchy + associated content for heading-wise summaries.
    const sections = [];
    const headingEls = Array.from(document.querySelectorAll('h1, h2, h3, h4, [role="heading"]'));
    let totalSectionChars = 0;
    let sectionsTruncated = false;
    for (let i = 0; i < headingEls.length; i++) {
      const h = headingEls[i];
      const hText = (h.textContent || '').trim().replace(/\s+/g, ' ');
      if (!hText) continue;
      const bodyParts = [];
      let sib = h.nextElementSibling;
      let steps = 0;
      while (sib && steps < 8 && !/^H[1-4]$/.test(sib.tagName) && sib.getAttribute('role') !== 'heading') {
        const t = (sib.innerText || sib.textContent || '').trim().replace(/\s+/g, ' ');
        if (t) bodyParts.push(t);
        sib = sib.nextElementSibling;
        steps++;
      }
      const sectionContent = bodyParts.join(' ').slice(0, 500);
      if (query && !hText.toLowerCase().includes(query) && !sectionContent.toLowerCase().includes(query)) {
        continue;
      }
      if (totalSectionChars + hText.length + sectionContent.length > 4500) {
        sectionsTruncated = true;
        break;
      }
      totalSectionChars += hText.length + sectionContent.length;
      sections.push({
        level: parseInt(h.tagName.slice(1), 10) || 2,
        heading: hText.slice(0, 140),
        content: sectionContent,
      });
    }

    return {
      ok: true,
      data: {
        title: document.title,
        url: location.href,
        query: query || undefined,
        sections: sections.length ? sections : undefined,
        truncated: truncated || sectionsTruncated,
        text: excerpt,
      },
    };
  }

  function executeGoBack() {
    history.back();
    return { ok: true, navigating: true };
  }

  /* ── Export ── */

  window.__vba = window.__vba || {};
  window.__vba.executors = {
    click: executeClick,
    fill: executeFill,
    select: executeSelect,
    check: executeCheck,
    uncheck: executeUncheck,
    scroll: executeScroll,
    press_key: executePressKey,
    navigate: executeNavigate,
    extract: executeExtract,
    wait_for_state: executeWaitForState,
    find_elements: executeFindElements,
    get_links: executeGetLinks,
    read_page: executeReadPage,
    go_back: executeGoBack,
  };
})();
