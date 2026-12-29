# bongo_web.py - web pages for Bongo AI and the user's own AI: read the page that is open in Freedom, click, type, scroll, tabs.
# The browser's own remote control (Chrome DevTools Protocol) through a pipe that only root can reach (freedom-pipe) - no port, nothing for websites to see.
# Clicks and keys come from the browser itself, as if the user had made them. Passwords are never typed or read here.
#   look()  the page as text, with a number for everything that can be used:  [12] button "Search"
#   click(12) or click("Search")   type(5, "words", enter)   scroll("down")   go(url)   back()   tabs()   tab(2)
#   fill("name Rahim, city Sylhet, tick the newsletter")   all boxes, lists and tick marks of a form in one go, by the words that stand at them
import json, os, pwd, re, socket, subprocess, time, unicodedata

DESK = os.environ.get('BONGO_DESK', '/run/bongo/desk.sock')
MINE = '/run/bongo/ai/tabs'      # the tabs the AI has opened for itself in this chat


class Bad(Exception):
    pass


JS = r'''(() => {
  const W = window, B = W.__bongo = W.__bongo || {n: 9, of: new WeakMap(), at: new Map()}
  const num = e => { let k = B.of.get(e); if (!k) { k = ++B.n; B.of.set(e, k); B.at.set(k, new WeakRef(e)) } return k }
  const cut = (s, n) => { s = (s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s }
  const shown = e => { const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return null; const s = getComputedStyle(e); return s.visibility === 'hidden' || +s.opacity === 0 ? null : r }
  const ltext = (l, e) => { let t = ''; const w = n => { if (n === e) return; if (n.nodeType === 3) t += n.data + ' '; else if (n.nodeType === 1 && !/^(SELECT|TEXTAREA|SCRIPT|STYLE|BUTTON)$/.test(n.tagName)) for (const c of n.childNodes) w(c) }; w(l); return t }
  const name = e => {
    let t = e.getAttribute('aria-label') || ''
    const by = e.getAttribute('aria-labelledby'); if (!t && by) t = by.split(/\s+/).map(i => (e.getRootNode().getElementById?.(i) || {}).textContent || '').join(' ')
    if (!t && e.labels && e.labels.length) t = [...e.labels].map(l => ltext(l, e)).join(' ')
    if (!t && /^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName)) t = e.placeholder || e.title || (/^(submit|button|reset)$/.test(e.type) ? e.value : '') || e.name || ''
    if (!t) t = e.innerText || e.title || e.getAttribute('alt') || ''
    if (!t.trim()) { const i = e.querySelector?.('img[alt],svg title,[aria-label],[title]'); if (i) t = i.getAttribute('alt') || i.getAttribute('aria-label') || i.getAttribute('title') || i.textContent }
    return cut(t, 90)
  }
  const role = e => {
    const T = e.tagName, r = e.getAttribute('role'), y = (e.type || '').toLowerCase()
    if (T === 'INPUT') return /^(submit|button|reset|image)$/.test(y) ? 'button' : y === 'checkbox' ? 'checkbox' : y === 'radio' ? 'choice' : y === 'range' ? 'slider' : y === 'file' ? 'file' : y === 'hidden' ? '' : 'box'
    if (T === 'TEXTAREA' || (e.isContentEditable && !e.parentElement?.isContentEditable)) return 'box'
    if (T === 'SELECT') return 'list'
    if (T === 'BUTTON' || T === 'SUMMARY' || r === 'button') return 'button'
    if (T === 'A' && e.href) return 'link'
    if (/^(link|tab|menuitem|option|checkbox|switch|radio|combobox|textbox|searchbox|menuitemradio|menuitemcheckbox)$/.test(r || '')) return {combobox: 'box', textbox: 'box', searchbox: 'box', radio: 'choice', menuitemradio: 'choice', menuitemcheckbox: 'checkbox'}[r] || r
    if (e.onclick || (e.getAttribute('tabindex') === '0' && T !== 'BODY' && getComputedStyle(e).cursor === 'pointer')) return 'button'
    return ''
  }
  const state = (e, r) => {
    if (r === 'box') return e.type === 'password' ? ' (password)' : (e.value ?? e.innerText ?? '').trim() ? ' = "' + cut(e.value ?? e.innerText, 60) + '"' : ' (empty)'
    if (r === 'list') return ' = "' + cut(e.selectedOptions?.[0]?.text, 40) + '" of ' + [...e.options].slice(0, 12).map(o => cut(o.text, 24)).join(' / ')
    if (r === 'checkbox' || r === 'choice' || r === 'switch') return (e.checked ?? e.getAttribute('aria-checked') === 'true') ? ' (on)' : ' (off)'
    if (r === 'slider') return ' = ' + e.value
    return (e.disabled || e.getAttribute('aria-disabled') === 'true' ? ' (disabled)' : '') + (e.getAttribute('aria-expanded') === 'true' ? ' (open)' : '') + (e.getAttribute('aria-selected') === 'true' ? ' (chosen)' : '')
  }
  const BLOCK = /^(P|DIV|LI|H1|H2|H3|H4|H5|H6|TR|SECTION|ARTICLE|MAIN|HEADER|FOOTER|NAV|UL|OL|TABLE|FORM|PRE|BLOCKQUOTE|DD|DT|FIGCAPTION|LABEL|BR|HR|ASIDE)$/
  B.look = o => {
    const out = [], H = innerHeight, all = o.all; let line = '', top = 0, below = 0, above = 0
    let said = ''                                              // the name of the last control: a label that only repeats it is left out
    const end = () => { const t = line.replace(/\s+/g, ' ').trim(); if (t && t !== said && !/^[|#\s]+$/.test(t)) out.push(t); if (t) said = ''; line = '' }
    let href = ''; const cnt = {}, SAME = new Set(['action menu', 'more', 'more options', 'share', 'save', 'reply', 'like', 'comment', 'more actions', 'options', 'show more', 'follow', 'add to wishlist'])
    const top1 = [...document.querySelectorAll('dialog[open],[role=dialog],[aria-modal=true]')].filter(e => shown(e) && e.getBoundingClientRect().height > 60).pop()
    const main = top1 ? null : [...document.querySelectorAll('main,[role=main],article')].find(e => { const r = shown(e); return r && r.height > 150 && r.width > innerWidth * 0.3 })
    let past = null
    const walk = (e, inRow) => {
      if (e === past) return
      if (e.nodeType === 3) { if (e.data.trim()) { if (inRow.skip) return; line += (line && !line.endsWith(' ') ? ' ' : '') + e.data } return }
      if (e.nodeType !== 1 || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|HEAD|IFRAME)$/.test(e.tagName) || e.getAttribute('aria-hidden') === 'true' && !e.contains(document.activeElement)) {
        if (e.nodeType === 1 && e.tagName === 'IFRAME') { try { const d = e.contentDocument; if (d && d.body && shown(e)) { end(); walk(d.body, {}) } } catch (x) {} }
        return
      }
      const s = getComputedStyle(e); if (s.display === 'none') return
      const r = e.getBoundingClientRect(), has = r.width > 1 && r.height > 1
      if (has && !all) { if (r.bottom < -40) { above++; return } if (r.top > H + 40) { below++; return } }
      const k = has || e.tagName === 'INPUT' ? role(e) : ''
      const blk = BLOCK.test(e.tagName) || /^(block|flex|grid|table|list-item)$/.test(s.display)
      if (blk) end()
      if (blk && !inRow.plain && /^(P|LI|DD|TD|BLOCKQUOTE|DIV|FIGCAPTION)$/.test(e.tagName)) { let w = 0; for (const c of e.childNodes) if (c.nodeType === 3) w += c.data.trim().length; if (w > 40) inRow = {plain: true} }      // running text: its links are words (they can still be clicked by their name)
      if (k === 'link' && inRow.plain) { line += (line ? ' ' : '') + name(e); return }
      if (k && has && s.visibility !== 'hidden') {
        const n = name(e); if (k === 'link') { if (e.href === href) return; href = e.href } else if (k === 'button' && SAME.has(n.toLowerCase())) { const c = cnt[n] = (cnt[n] || 0) + 1; if (c > 2) return }
        const h = /^H[1-6]$/.test(e.parentElement?.tagName || '') || e.querySelector?.('h1,h2,h3')
        if (n || k !== 'link' && k !== 'button') { if (h) end(); line += (line ? ' ' : '') + '[' + num(e) + '] ' + (k === 'link' ? n : k + ' "' + n + '"') + state(e, k); if (h) end(); if (k === 'choice' || k === 'checkbox') { end(); said = n } }
        if (blk) end(); return
      }
      if (e.tagName === 'IMG') { const a = cut(e.alt, 60); if (a && has && r.width > 60) line += ' (picture: ' + a + ')'; return }
      if (/^H[1-6]$/.test(e.tagName)) line += '# '
      if (s.visibility === 'hidden') { for (const c of e.children) walk(c, inRow); return }
      const kids = e.shadowRoot ? [...e.shadowRoot.childNodes, ...e.childNodes] : e.tagName === 'SLOT' && e.assignedNodes().length ? e.assignedNodes() : e.childNodes
      for (const c of kids) walk(c, inRow)
      if (blk || e.tagName === 'TD' || e.tagName === 'TH') { if (blk) end(); else line += ' | ' }
    }
    if (main) { walk(main, {}); end(); out.push('--- around it:'); past = main }      // what the page is about comes first, menus and side columns after it
    walk(top1 || document.body || document.documentElement, {}); end()
    if (out[out.length - 1] === '--- around it:') out.pop()
    const res = [], one = /^(\[\d+\] [^\[]{1,40})$/                  // short links one after the other share a line
    for (const l of out) { const p = res[res.length - 1]; if (l === p) continue; if (p && one.test(l) && /^\[\d+\][^\n]*$/.test(p) && !/[.:!?]$/.test(p) && p.length + l.length < 150 && one.test(p.split(' · ').pop())) res[res.length - 1] = p + ' · ' + l; else res.push(cut(l, o.line || 300)) }
    const d = document.scrollingElement || document.documentElement
    return {title: document.title, url: location.href, dialog: !!top1, lines: res, pos: Math.round(100 * (d.scrollTop + H) / Math.max(d.scrollHeight, H)), more: d.scrollTop + H < d.scrollHeight - 40, up: d.scrollTop > 40}
  }
  const ORD = {first: 1, '1st': 1, top: 1, second: 2, '2nd': 2, third: 3, '3rd': 3, fourth: 4, '4th': 4, fifth: 5, '5th': 5, last: -1}
  const KIND = {video: 'a[href*="watch?v="],a[href*="youtu.be/"],a[href*="/video"],a[href*="/shorts/"],a[href*="/reel"]', result: 'h3 a[href],h2 a[href],a[href]:has(h3),a[href]:has(h2)', picture: 'a[href] img,button img,[role=button] img', button: 'button,[role=button],input[type=submit]'}
  const nth = q => {                                           // "the first video", "2nd result", "last link"
    const m = q.match(/^(?:the )?(first|1st|top|second|2nd|third|3rd|fourth|4th|fifth|5th|last)\s+(?:\w+\s+)?(video|movie|song|result|link|picture|image|photo|button|item|product|article|post|story|news|one)s?$/)
    if (!m) return null
    const k = {movie: 'video', song: 'video', image: 'picture', photo: 'picture'}[m[2]] || m[2], root = [...document.querySelectorAll('main,[role=main],#rso,#search')].find(e => shown(e) && e.getBoundingClientRect().height > 150) || document
    const ad = e => e.closest('ytd-ad-slot-renderer,ytd-promoted-video-renderer,[data-text-ad],[aria-label="Ads"],[id^=tads],.ads,.ad,.sponsored')
    const list = s => { const by = new Map(); for (const e of root.querySelectorAll(s)) { if (!shown(e) || ad(e)) continue; const u = e.closest('a[href]')?.href || e, n = name(e).length, o = by.get(u); if (!o || n > o[1] && k !== 'picture') by.set(u, [e, n]) }      // one place, one entry: the link with the most words
      return [...by.values()].filter(x => k === 'picture' || k === 'button' || x[1] >= (KIND[k] ? 4 : 12)).map(x => x[0]) }
    let l = list(KIND[k] || KIND.result); if (!l.length && k !== 'video' && k !== 'button') l = list('a[href]')
    const e = l[ORD[m[1]] < 0 ? l.length - 1 : ORD[m[1]] - 1]; return e ? (k === 'picture' ? e.closest('a,button,[role=button]') : e) : null
  }
  const wds = s => s.toLowerCase().replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim().split(' ').filter(Boolean)
  const get = (q, want) => {
    if (typeof q === 'number') return B.at.get(q)?.deref() || (q > 0 && q < 6 ? nth(['', 'first', 'second', 'third', 'fourth', 'fifth'][q] + ' one') : null)      // the numbers begin with 10: "1" is the first result
    q = q.toLowerCase().replace(/^\[?\d+\]\s*/, '').replace(/^["“'](.*)["”']$/, '$1').trim(); let best = nth(q), bs = 0; if (best) return best
    const bare = q.replace(/^the /, '').replace(/ (button|link|box|field|bar|icon|tab|menu|input|option)$/, ''), qw = wds(bare), kind = / (box|field|bar|input)$/.test(q) ? 'box' : want
    const go = root => { for (const e of root.querySelectorAll('*')) { if (e.shadowRoot) go(e.shadowRoot); const k = role(e); if (!k || !shown(e)) continue
      const n = name(e).toLowerCase(); if (!n) continue
      let s = n === q || n === bare ? 4 : n.startsWith(bare) ? 3 : n.includes(bare) ? 2 : bare.includes(n) && n.length > 3 ? 1 : 0
      if (!s && qw.length > 1) { const nw = wds(n), hit = qw.filter(w => nw.some(x => x === w || w.length > 3 && x.startsWith(w))).length / qw.length; if (hit > 0.65) s = hit }
      if (s && k === kind) s += kind === 'box' ? 1.5 : 0.5
      if (s > bs) { bs = s; best = e } } }
    go(document)
    if (!best && /^(submit|send|save|ok|the form|form)$/.test(bare)) { const a = document.activeElement?.closest?.('form') || [...document.forms].filter(shown).pop(); if (a) best = [...a.querySelectorAll('[type=submit],button:not([type]),input[type=image]')].filter(shown).pop() || null }
    return best
  }
  B.spot = (q, want) => {                                      // where to click it
    const e = get(q, want); if (!e || !e.isConnected) return null
    const lb = /^(checkbox|radio)$/.test(e.type) && !shown(e) && [...e.labels || []].find(shown), at = lb || e
    at.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'})
    let r = at.getBoundingClientRect(); if (r.width < 1 || r.height < 1) { const c = [...e.querySelectorAll('*')].find(x => shown(x)); if (c) r = c.getBoundingClientRect() }
    let x = 0, y = 0; for (let w = e.ownerDocument.defaultView; w !== W && w.frameElement; w = w.parent) { const f = w.frameElement.getBoundingClientRect(); x += f.left; y += f.top }
    const cx = Math.min(Math.max(r.left + r.width / 2, 1), innerWidth - 1), cy = Math.min(Math.max(r.top + r.height / 2, 1), innerHeight - 1)
    const o = e.getRootNode().elementFromPoint?.(cx, cy), free = !o || o === e || e.contains(o) || o.contains(e) || at.contains(o) || o.closest?.('label')?.control === e
    return {x: x + cx, y: y + cy, name: name(e), role: role(e), free, over: free ? '' : name(o) || o.tagName.toLowerCase(), pass: e.type === 'password', sel: e.tagName === 'SELECT', off: !!e.disabled,
      n: num(e), href: e.closest?.('a[href]')?.href || '', send: e.type === 'submit' && !!e.form, form: cut((e.closest?.('form') || {}).innerText, 200)}
  }
  B.form = () => {                                             // every box, list and tick mark of the page, with the words that stand at it
    const out = [], tops = [...document.querySelectorAll('dialog[open],[role=dialog],[aria-modal=true]')].filter(e => shown(e) && e.getBoundingClientRect().height > 60 && e.querySelector('input,select,textarea,[role=textbox]'))
    const before = e => {                                      // no label: the text before it, in the same row or just above it
      for (let p = e, i = 0; p && p !== document.body && i < 4; p = p.parentElement, i++) {
        let s = p.previousSibling, stop = false
        while (s && !stop) {
          if (s.nodeType === 1 && (/^(INPUT|SELECT|TEXTAREA|BUTTON|H1|H2)$/.test(s.tagName) || s.querySelector('input,select,textarea,button'))) stop = true
          else { const t = s.nodeType === 3 ? s.data : s.nodeType === 1 && !/^(SCRIPT|STYLE)$/.test(s.tagName) ? s.innerText : ''; if (t && t.trim()) return cut(t, 90); s = s.previousSibling }
        }
        if (stop) break
      }
      return ''
    }
    const words = e => { const own = name(e), sure = own && own !== e.name && own !== cut(e.placeholder, 90); if (sure) return own; const b = before(e); return b && (b.length < 50 || !own) ? b : own }
    const group = e => { const g = e.closest('fieldset,[role=radiogroup],[role=group],[role=listbox]'); if (g) { const l = g.querySelector(':scope > legend'); const n = l ? l.innerText : g.getAttribute('aria-label') || (g.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => document.getElementById(i)?.innerText || '').join(' '); if (n && n.trim()) return cut(n, 90) }
      const all = e.name ? [...e.getRootNode().querySelectorAll('input[name="' + CSS.escape(e.name) + '"]')] : []; let p = e; while (p.parentElement && all.some(x => !p.contains(x))) p = p.parentElement; return all.length > 1 ? before(p) : '' }
    const go = root => { for (const e of root.querySelectorAll('*')) {
      if (e.shadowRoot) go(e.shadowRoot)
      if (e.tagName === 'IFRAME') { try { if (e.contentDocument && shown(e)) go(e.contentDocument) } catch (x) {} continue }
      const list = e.getAttribute('role') === 'listbox' && e.tagName !== 'SELECT' && !e.querySelector('input'), k = list ? 'open' : e.getAttribute('role') === 'combobox' && !/^(INPUT|TEXTAREA)$/.test(e.tagName) ? 'open' : role(e)
      if (!/^(box|list|checkbox|choice|switch|slider|open)$/.test(k) || e.disabled || e.readOnly && !/date|time/.test(e.type) || e.getAttribute('aria-disabled') === 'true') continue
      if (!shown(e) && ![...e.labels || []].some(shown)) continue
      out.push({n: num(e), k, name: words(e), alt: [e.placeholder, e.name, e.id, e.title, e.autocomplete, e.type === 'email' ? 'email' : e.type === 'tel' ? 'phone' : ''].filter(x => x && x !== 'on' && x !== 'off').join(' ').slice(0, 160), type: k === 'box' ? e.type || 'text' : '',
        group: k === 'choice' || k === 'checkbox' ? group(e) : '', key: k === 'choice' ? (e.name || '') + '|' + (e.name ? '' : group(e)) : '', val: k === 'box' ? String(e.value ?? e.innerText ?? '').trim().slice(0, 80) : k === 'list' && e.value ? cut(e.selectedOptions?.[0]?.text, 60) : '',
        auto: k === 'box' && (e.getAttribute('role') === 'combobox' || /list|both/.test(e.getAttribute('aria-autocomplete') || '')), opts: k === 'list' ? [...e.options].slice(0, 400).map(o => cut(o.text, 70)) : list ? [...e.querySelectorAll('[role=option]')].map(o => cut(o.innerText || o.getAttribute('data-value') || '', 70)) : [],
        on: (e.checked ?? e.getAttribute('aria-checked') === 'true') === true, need: e.required || e.getAttribute('aria-required') === 'true', pass: e.type === 'password', bad: k === 'box' && !!e.value && e.validity && !e.validity.valid ? e.validationMessage : ''})
    } }
    go(tops.pop() || document); return out.slice(0, 200)
  }
  B.put = (q, v) => { const e = get(q); if (!e) return null; e.focus?.(); e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); return e.value }      // dates, times, sliders
  B.on = q => { const e = get(q); return e ? (e.checked ?? e.getAttribute('aria-checked') === 'true') === true : null }
  B.press = q => { const e = get(q); if (e) (e.labels?.[0] && !shown(e) ? e.labels[0] : e).click() }
  B.option = t => {                                            // in a list that has just opened: the line with these words
    const l = t.toLowerCase().trim(), all = [...document.querySelectorAll('[role=option],[role=menuitem],[role=listbox] li')].filter(shown), w = e => (e.innerText || e.getAttribute('aria-label') || '').toLowerCase().trim()
    const e = all.find(e => w(e) === l) || all.find(e => w(e).startsWith(l)) || all.find(e => w(e).includes(l)); return e ? num(e) : 0
  }
  B.pick = (q, t) => { const e = get(q); if (!e || !e.options) return ''; const l = t.toLowerCase(), o = [...e.options].find(o => o.text.trim().toLowerCase() === l) || [...e.options].find(o => o.text.trim().toLowerCase().startsWith(l)) || [...e.options].find(o => o.text.toLowerCase().includes(l)); if (!o) return ''
    e.value = o.value; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); return o.text.trim() }
  B.clear = q => { const e = get(q); if (!e) return; e.focus(); if (e.select) e.select(); else { const s = getSelection(), g = document.createRange(); g.selectNodeContents(e); s.removeAllRanges(); s.addRange(g) } }
  B.ring = (q, t) => {                                         // a ring with a word at it; it does not take clicks
    document.getElementById('bongo-ring')?.remove(); if (q === null) return
    const e = get(q); if (!e) return
    const h = document.createElement('div'); h.id = 'bongo-ring'; h.style.cssText = 'position:fixed;inset:0;z-index:2147483647;pointer-events:none'
    const s = h.attachShadow({mode: 'closed'}), a = document.createElement('div'), b = document.createElement('div'); s.append(a, b); b.textContent = t
    const put = () => { if (!h.isConnected) return; const r = e.getBoundingClientRect(); a.style.cssText = `position:absolute;left:${r.left - 7}px;top:${r.top - 7}px;width:${r.width + 8}px;height:${r.height + 8}px;border:3px solid #4f8cff;border-radius:12px;box-shadow:0 0 0 6px #4f8cff44`
      b.style.cssText = `position:absolute;left:${Math.max(8, Math.min(r.left, innerWidth - 260))}px;top:${r.bottom + 14 > innerHeight - 40 ? r.top - 50 : r.bottom + 14}px;max-width:240px;padding:7px 13px;border-radius:11px;background:#4f8cff;color:#fff;font:600 14px sans-serif`; requestAnimationFrame(put) }
    document.documentElement.append(h); put()
  }
  B.text = () => { const m = document.querySelector('article,main,[role=main]') || document.body; return cut2(m ? m.innerText : '') }
  const cut2 = s => (s || '').replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n').trim().slice(0, 60000)
  return true
})()'''


# ------------------------------------------------------------------ "name Rahim, city Sylhet, tick the boots": which words belong to which box
def _nfc(s):
    return unicodedata.normalize('NFC', s)


SAME = {_nfc(w): l.split()[0] for l in (
    'name fullname naam nam নাম', 'email mail ইমেইল ইমেল মেইল', 'phone mobile tel telephone cell cellphone ফোন মোবাইল', 'city town shohor shahor শহর', 'address street thikana ঠিকানা', 'age boyos boyosh বয়স', 'country desh দেশ',
    'birthday dob birth bday born jonmo জন্ম জন্মদিন জন্মতারিখ', 'message comment comments note notes montobbo বার্তা মন্তব্য', 'gender sex lingo লিঙ্গ', 'zip postcode postal zipcode', 'subject topic bishoy বিষয়', 'quantity qty poriman পরিমাণ',
    'number no num nombor nambar নম্বর নাম্বার', 'job occupation profession pesha পেশা', 'company organisation organization firm', 'password passcode pin পাসওয়ার্ড', 'date tarikh তারিখ', 'time shomoy somoy সময়', 'last surname family', 'first given')
    for w in l.split()}
SMALL = set(_nfc('your my the a an of please enter type select choose pick is are optional required here this that it and or in on to for with i am have has want would like do you what which amar apnar tomar আমার আপনার তোমার field box list ta ti টা টি').split())
LEAD = set(_nfc('please now then also fill in out up write type enter put set use give choose select pick with as my the amar আমার আর এবং').split())
LINK = set(_nfc(': = - -> is are to as be hobe holo hocche hoy হবে হলো হচ্ছে হল').split())
YES, NO = set(_nfc('yes on true ticked tick checked check ha hae haan ji হ্যাঁ হা জি').split()), set(_nfc('no off false unticked untick unchecked uncheck na nai না').split())
TICK = re.compile(_nfc(r"(?i)^(?:please\s+)?(?P<v>tick|check|mark|enable|activate|accept|agree|turn on|switch on|untick|uncheck|unmark|clear|disable|turn off|switch off|(?:do not|don.?t) (?:tick|check|accept))\s+(?:off\s+|on\s+|to\s+)?(?:the\s+)?(?P<x>.+?)(?:\s+(?:box|checkbox|option))?$"))
TICKBN = re.compile(_nfc(r'(?i)^(?P<x>.+?)(?:\s?(?:e|te|এ|তে|-এ))?\s+(?:tick|টিক)(?:\s*(?P<no>tule|তুলে))?\s*(?:dao|daw|dio|koro|দাও|দিও|করো|মারো)$'))
INTO = re.compile(r'(?i)^(?:please\s+)?(?:choose|select|pick|set|put|write|type|enter|use|give)\s+(?P<v>.+?)\s+(?P<p>as|for|in|into|from|to)\s+(?:the\s+|my\s+|your\s+)?(?P<l>.+?)(?:\s+(?:box|field|list|menu))?$')
CUTS = re.compile(_nfc(r'(\s*[,;\n।]\s*(?:(?:and|then|also|ar|ebong|tarpor|এবং|আর|তারপর)\s+)*|\s+(?:and|then|ar|ebong|tarpor|এবং|আর|তারপর)\s+)'), re.I)
MONTHS = {m: i + 1 for i, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split())}


def _w(s):                       # the words that count: small ones left out, words for the same thing made equal
    s = re.sub(r'(?<=[a-z])(?=[A-Z])|[_\-]', ' ', _nfc(s).replace('e-mail', 'email').replace('E-mail', 'email')).lower().replace("'s", '')
    return [SAME.get(x, x) for x in re.findall(r'[\w\u0980-\u09ff]+', s) if x not in SMALL]


def digits(s):
    return ''.join(str('০১২৩৪৫৬৭৮৯'.index(c)) if c in '০১২৩৪৫৬৭৮৯' else c for c in s)


def iso_date(s):                 # "5 March 1990", "March 5, 1990", "05/03/1990" (day first) -> "1990-03-05"
    s = digits(s).lower(); n = [int(x) for x in re.findall(r'\d+', s)]; m = next((MONTHS[w[:3]] for w in re.findall('[a-z]+', s) if w[:3] in MONTHS), 0)
    if m and len(n) >= 2:
        d, y = (n[1], n[0]) if n[0] > 31 else (n[0], n[1])
    elif len(n) >= 3:
        y, m, d = n[:3] if n[0] > 31 else (n[2], n[1], n[0])
        if m > 12 >= d:
            m, d = d, m
    else:
        return None
    y += 0 if y > 99 else 2000 if y < 40 else 1900
    return '%04d-%02d-%02d' % (y, m, d) if 1 <= m <= 12 and 1 <= d <= 31 else None


def clock24(s):                  # "5:30 pm" -> "17:30"
    m = re.search(r'(\d{1,2})(?:[:.](\d\d))?\s*([ap])?', digits(s).lower()); h = int(m[1]) if m else 99
    return '%02d:%02d' % (h % 12 + (12 if m[3] == 'p' else 0) if m[3] else h, int(m[2] or 0)) if h < 24 else None


def questions(fields):           # the round choices of one question become one list; a field has a name, other words for it and perhaps lines to choose from
    out, by = [], {}
    for f in fields:
        if f['k'] == 'choice':
            g = by.get(f['key'])
            if g is None:
                g = by[f['key']] = dict(f, k='group', name=f['group'], alt=f['key'].split('|')[0], opts=[], ns=[], val=''); out.append(g)
            g['opts'].append(f['name']); g['ns'].append(f['n']); g['val'] = f['name'] if f['on'] else g['val']; g['need'] |= f['need']
        else:
            out.append(f)
    return out


def line_of(f, v):               # the line of a list that is meant by these words -> its text, or ''
    w = _w(v) or [_nfc(v).lower().strip()]; best = (0, '')
    for o in f['opts']:
        x = _w(o) or [_nfc(o).lower().strip()]
        s = 3 if x == w else 2 if x[:len(w)] == w else 1 if set(w) <= set(x) else 0
        if s and s + 1 / (1 + len(x)) > best[0]:
            best = (s + 1 / (1 + len(x)), o)
    return best[1]


def understand(text, fields):    # -> ([(field, value)], [the words that fit nowhere]);  value: words, or True / False for a tick mark
    keep = []; t = re.sub(r'["“]([^"”]+)["”]', lambda m: (keep.append(m[1]), '\x01%d\x02' % (len(keep) - 1))[1], _nfc(text).strip(' .।'))
    back = lambda s: re.sub('\x01(\\d+)\x02', lambda m: keep[int(m[1])], s).strip()
    fs, got, miss, tick = questions(fields), [], [], None; cut = CUTS.split(t); taken = lambda f: any(g is f for g, _v in got)

    def by_label(w, kinds=None):                          # the field whose words hold all of these, the closest first
        best = (0, None)
        for f in fs:
            if kinds and f['k'] not in kinds or not w:
                continue
            a = set(_w(f['name'])); s = 2 + len(set(w)) / len(a) if a and set(w) <= a else 1 + 0.5 / (1 + len(a)) if set(w) <= a | set(_w(f['alt'])) else 0
            s -= 0.6 if s and taken(f) else 0
            if s > best[0]:
                best = (s, f)
        return best[1]

    def marks(x, on):                                     # a tick mark or a choice with these words
        w = _w(x); f = by_label(w, ('checkbox', 'switch')) if w else None
        if f:
            return f, on
        l = [(g, line_of(g, x)) for g in fs if g['k'] in ('group', 'list', 'open')] if on else []
        return next(((g, o) for g, o in l if o and not taken(g)), None) or next(((g, o) for g, o in l if o), None)

    def one(p):
        nonlocal tick
        m = TICK.match(p) or TICKBN.match(p)
        if m:
            on = not m['no'] if 'no' in m.groupdict() else not re.match(r"(?i)un|clear|disable|turn off|switch off|do", m['v']); r = marks(back(m['x']), on)
            if r:
                tick = on; return r
        m = INTO.match(p)
        if m:
            f = by_label(_w(m['l'])); v = m['v']
            if not f and m['p'] == 'to':
                f, v = by_label(_w(m['v'])), m['l']
            if f:
                return value(f, back(v))
        tk = p.split()
        while tk and tk[0].lower() in LEAD and len(tk) > 1:
            tk = tk[1:]
        m = re.match(r'^([^\d:=/]+)[:=](?!//)(.+)$', tk[0]) if tk else None
        if m:
            tk = [m[1] + ':', m[2]] + tk[1:]
        best = None
        for k in range(min(len(tk), 8), 0, -1):
            w = _w(' '.join(tk[:k])); f = by_label(w)
            if f and (not best or len(set(w)) > best[0] or len(set(w)) == best[0] and k < best[1]):
                v = tk[k:]
                while v and v[0].lower().strip('.') in LINK:
                    v = v[1:]
                r = value(f, back(' '.join(v)))
                if r:
                    best = (len(set(w)), k, r)
        if best:
            return best[2]
        q = back(p); m = re.search(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+', q)
        if m:
            f = next((f for f in fs if f['k'] == 'box' and 'email' in _w(f['name'] + ' ' + f['alt'])), None)
            if f:
                return f, m[0]
        m = re.fullmatch(r'\+?[\d\s()-]{8,}', digits(q)); f = next((f for f in fs if f['k'] == 'box' and 'phone' in _w(f['name'] + ' ' + f['alt'])), None) if m else None
        if f:
            return f, digits(q)
        m = re.search(r'(?i)\b(\d{1,3})\s*(?:years?(?: old)?|yrs?|bochor|bochor)\b', digits(q)); f = by_label(['age']) if m else None
        if f:
            return f, m[1]
        w = _w(q)
        if tick is not None or len(w) < 5:                # "... and the ball", "male", "I live in Sylhet"
            r = marks(q, True if tick is None else tick) if tick is not None or len(w) < 3 else None
            if r:
                return r
            for g in fs:
                for o in g['opts'] if g['k'] in ('group', 'list', 'open') and not taken(g) else ():
                    x = _w(o)
                    if x and len(''.join(x)) > 2 and any(w[i:i + len(x)] == x for i in range(len(w))):
                        return g, o
        return None

    def value(f, v):
        if f['k'] in ('checkbox', 'switch'):
            return (f, True) if not v or v.lower() in YES else (f, False) if v.lower() in NO else None
        if not v:
            return None
        if f['k'] == 'group':
            o = line_of(f, v); return (f, o) if o else None
        return f, (line_of(f, v) or v) if f['k'] == 'list' else v

    for i in range(0, len(cut), 2):
        p = cut[i].strip(' .')
        if not p:
            continue
        r = one(p)
        if r:
            f, v = r; w = _w(p.split()[0]) if p.split() else []
            if f['k'] == 'box' and w == ['name'] and set(_w(f['name'])) & {'first', 'last'} and ' ' in v:      # "name Rahim Uddin" for a form with first and last name
                a, z = by_label(['first', 'name']), by_label(['last', 'name'])
                if a and z and a is not z:
                    got += [(a, v.rsplit(' ', 1)[0]), (z, v.rsplit(' ', 1)[1])]; continue
            got = [x for x in got if x[0] is not f or f['k'] == 'group' and x[1] != v]; got.append((f, v))
        elif got and got[-1][0]['k'] == 'box' and i and got[-1][0]['type'] in ('text', 'textarea', 'search', 'date', '') and tick is None:      # "12 Green Road, Dhaka": the comma belongs to the words
            got[-1] = (got[-1][0], got[-1][1] + (re.sub(r'\s+', ' ', cut[i - 1]) if cut[i - 1].strip() != ',' else ', ') + back(p))
        else:
            miss.append(back(p))
    return got, miss


def desk(line, wait=5.0):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC); s.settimeout(wait)
    try:
        s.connect(DESK); s.sendall(line.encode() + b'\n'); b = b''
        while not re.search(rb'(?:^|\n)(ok|err)(?:\t[^\n]*)?\n$', b):
            d = s.recv(65536)
            if not d:
                break
            b += d
        return b.decode('utf-8', 'replace').strip('\n').split('\n')
    except OSError:
        return []
    finally:
        s.close()


class Web:
    def __init__(self):
        self.s, self.n, self.buf, self.ev, self.ses, self.tid, self.ctx, self.seen, self.told = None, 0, b'', [], '', '', 0, None, False

    # -------------------------------------------------------------- the pipe
    def link(self):
        if self.s:
            return
        try:
            p = '/run/user/%d/control' % pwd.getpwnam('freedom').pw_uid
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC); s.settimeout(20); s.connect(p); self.s = s
        except (OSError, KeyError):
            raise Bad('Freedom is not open.')

    def close(self):
        if self.s:
            self.s.close(); self.s = None; self.ses = self.tid = ''; self.buf = b''; self.ev = []

    def msg(self, end):
        while b'\0' not in self.buf:
            self.s.settimeout(max(0.05, end - time.monotonic()))
            try:
                d = self.s.recv(262144)
            except socket.timeout:
                raise Bad('The page does not answer.')
            if not d:
                self.close(); raise Bad('Freedom was closed.')
            self.buf += d
        m, self.buf = self.buf.split(b'\0', 1)
        return json.loads(m)

    def call(self, method, _t=20, _ses=None, **a):
        self.link(); self.n += 1; m = {'id': self.n, 'method': method, 'params': a}
        if _ses is None and self.ses and not method.startswith(('Target.', 'Browser.')):
            m['sessionId'] = self.ses
        elif _ses:
            m['sessionId'] = _ses
        try:
            self.s.sendall(json.dumps(m).encode() + b'\0')
        except OSError:
            self.close(); raise Bad('Freedom was closed.')
        end = time.monotonic() + _t
        while True:
            r = self.msg(end)
            if r.get('id') == self.n:
                if 'error' in r:
                    raise Bad(r['error'].get('message', 'error'))
                return r.get('result', {})
            if 'method' in r and len(self.ev) < 400:
                self.ev.append(r)

    # -------------------------------------------------------------- tabs
    def pages(self):
        return [t for t in self.call('Target.getTargets')['targetInfos'] if t['type'] == 'page' and not t['url'].startswith(('devtools://', 'chrome://omnibox'))]

    def front(self):                                # the tab the user sees: its title is the title of the window
        ts = self.pages()
        if not ts:
            raise Bad('No page is open.')
        t = [x.split('\t') for x in desk('windows')]; names = [x[3] for x in t if len(x) > 4 and (x[1] == 'freedom' or 'reedom' in x[3])]
        for n in names:
            for p in ts:
                if p['title'] and n.startswith(p['title']):
                    return p
        return next((p for p in ts if p['targetId'] == self.tid), ts[0])

    def attach(self, t=None):
        t = t or self.front()
        if t['targetId'] != self.tid or not self.ses:
            if self.ses:
                try:
                    self.call('Target.detachFromTarget', sessionId=self.ses)
                except Bad:
                    pass
            self.tid = t['targetId']; self.ctx = 0; self.told = False
            self.ses = self.call('Target.attachToTarget', targetId=self.tid, flatten=True)['sessionId']
        return t

    def acting(self):                               # from here on the AI uses this tab, not the user: websites may know that (navigator.webdriver is true until we let go of it)
        if not self.told:
            self.told = True
            try:
                self.call('Emulation.setAutomationOverride', enabled=True)
            except Bad:
                pass

    def js(self, code, t=15):                       # in a world of its own: the page cannot see or change it
        for again in (0, 1):
            if not self.ctx:
                f = self.call('Page.getFrameTree', _t=t)['frameTree']['frame']['id']
                self.ctx = self.call('Page.createIsolatedWorld', frameId=f, worldName='bongo')['executionContextId']
                self.call('Runtime.evaluate', expression=JS, contextId=self.ctx, returnByValue=True)
            try:
                r = self.call('Runtime.evaluate', _t=t, expression=code, contextId=self.ctx, returnByValue=True, awaitPromise=True)
            except Bad as e:
                if again or 'context' not in str(e).lower():
                    raise
                self.ctx = 0; continue
            if 'exceptionDetails' in r:
                if not again and 'B is' in str(r['exceptionDetails']):
                    self.ctx = 0; continue
                raise Bad('The page could not be read (%s).' % str(r['exceptionDetails'].get('exception', {}).get('description', ''))[:90])
            return r['result'].get('value')

    def settle(self, t=8.0, quiet=0.5):             # until the page has loaded and stays the same for half a second
        t0 = time.monotonic(); end, last, since = t0 + t, None, t0
        while time.monotonic() < end:
            try:
                now = self.js('[document.readyState, location.href, document.body ? document.body.innerText.length : 0%s].join("|")' % (', performance.getEntriesByType("resource").length' if time.monotonic() - t0 < 1.5 else ''), 5)
            except Bad:
                self.ctx = 0; now = None
            if now != last:
                last, since = now, time.monotonic()
            elif now and now.startswith('complete') and time.monotonic() - since >= quiet or now and now.startswith('interactive') and time.monotonic() - since > 1.5:
                break
            time.sleep(0.12)
        self.ctx = 0

    # -------------------------------------------------------------- what the AI can do
    def look(self, limit=2600, all=False, new=False):  # new: only what was not there at the last look (after a click on the same page)
        self.attach(); r = self.js('__bongo.look(%s)' % json.dumps({'all': bool(all), 'line': 220 if limit < 5000 else 400}))
        o, n, was = [], 0, self.seen; lines = r['lines']; self.seen = (r['url'], set(lines))
        if new and was and was[0] == r['url']:
            l = [x for x in lines if x not in was[1] and x != '--- around it:']
            if len(l) < 0.6 * len(lines):
                return '%s (%s)\n%s' % (r['title'], r['url'][:150], 'New on the page' + (', a dialog:' if r['dialog'] else ':') + '\n' + '\n'.join(l)[:limit] if l else 'Nothing else changed on the page.')
        for l in lines:
            if n + len(l) > limit:
                o.append('...'); break
            o.append(l); n += len(l) + 1
        head = '%s (%s)%s' % (r['title'], r['url'][:150], ' - a dialog is open' if r['dialog'] else '')
        return head + '\n' + '\n'.join(o) + ('\n(%d %% of the page is read; "scroll down" shows more)' % r['pos'] if r['more'] and not all else '')

    def text(self, limit=8000):
        self.attach(); return (self.js('__bongo.text()') or '')[:limit]

    def spot(self, what, want=''):
        self.attach(); q = what if isinstance(what, int) else int(re.sub(r'\D', '', what)) if re.fullmatch(r'\s*[\[#]?\d+\]?\s*', str(what)) else str(what)
        r = self.js('__bongo.spot(%s, %s)' % (json.dumps(q), json.dumps(want)))
        if not r:
            raise Bad('There is no %s on this page. Look again.' % (what if isinstance(q, str) else 'number %s' % q))
        return q, r

    def mouse(self, x, y):                          # all three at once: the answer to a move alone waits for the next picture, 5 seconds when the window is behind others
        a = [dict(type=t, x=x, y=y, button='left' if k else 'none', buttons=1 if t == 'mousePressed' else 0, clickCount=k) for t, k in (('mouseMoved', 0), ('mousePressed', 1), ('mouseReleased', 1))]
        self.link(); self.acting()
        for p in a[:2]:
            self.n += 1; self.s.sendall(json.dumps({'id': self.n, 'method': 'Input.dispatchMouseEvent', 'params': p, 'sessionId': self.ses}).encode() + b'\0')
        self.call('Input.dispatchMouseEvent', **a[2])

    def raise_window(self):                         # what the AI does in the browser is there to be seen; and pages behind other windows are not drawn
        for l in desk('windows'):
            f = l.split('\t')
            if len(f) > 4 and f[1] == 'freedom' and f[4] != 'front':
                desk('open freedom'); time.sleep(0.35)

    def click(self, what):
        q, r = self.spot(what, 'button')
        if r['off']:
            raise Bad('"%s" cannot be used now.' % r['name'])
        if not r['free']:
            time.sleep(0.4); q, r = self.spot(what)
            if not r['free']:
                raise Bad('"%s" is covered by "%s". Close that first.' % (r['name'], r['over']))
        old = {t['targetId'] for t in self.pages()}; was = self.at(); self.mouse(r['x'], r['y']); time.sleep(0.15)
        self.moved(was, 5 if r['href'] and r['href'].split('#')[0] != was.split('#')[0] else 2 if r['send'] else 0, old); self.settle(); return r

    def at(self):                                   # the address of the page
        try:
            return self.js('location.href', 5)
        except Bad:
            self.ctx = 0; return ''

    def moved(self, was, t, old=None):              # wait until another page (or tab) has come, t seconds at most
        end = time.monotonic() + t
        while True:
            new = [x for x in self.pages() if x['targetId'] not in old] if old else []
            if new:                                 # it opened a new tab
                self.attach(new[0]); return
            if self.at() != was or time.monotonic() >= end:
                return
            time.sleep(0.12)

    def show(self, what, words, wait=60):          # "only show me": a ring around the place; the user does it -> the control's name
        q, r = self.spot(what)
        self.js('__bongo.ring(%s, %s)' % (json.dumps(q), json.dumps(words))); u = '[location.href, document.body.innerText.length, document.activeElement && document.activeElement.value].join("|")'
        was, end = self.js(u), time.monotonic() + wait
        while time.monotonic() < end:
            time.sleep(0.5)
            try:
                if self.js(u, 5) != was:
                    break
            except Bad:
                break
        self.settle(4)
        try:
            self.js('__bongo.ring && __bongo.ring(null)')
        except Bad:
            pass
        return r['name']

    def type(self, what, text, enter=None):         # enter None: a search box is sent off at once
        try:
            q, r = self.spot(what or 'search', 'box')
        except Bad:
            if what:
                raise
            q, r = None, self.js('(() => { const e = document.activeElement; return e && (/^(INPUT|TEXTAREA)$/.test(e.tagName) || e.isContentEditable) ? {name: e.getAttribute("aria-label") || e.placeholder || "the box", pass: e.type === "password"} : null })()')
            if not r:
                raise Bad('Say into which box: its number or name.')
        if q is None and not r['pass']:
            self.call('Input.insertText', text=text); return r
        if r['pass']:
            raise Bad('This is a password box: the user types passwords, not the AI.')
        if r['sel']:
            v = self.js('__bongo.pick(%s, %s)' % (json.dumps(q), json.dumps(text)))
            if not v:
                raise Bad('The list has no "%s".' % text)
            self.settle(3); return r
        if r['role'] != 'box':
            raise Bad('"%s" is a %s, not a box to write in.' % (r['name'], r['role'] or 'text'))
        q = r['n']; self.mouse(r['x'], r['y']); self.js('__bongo.clear(%s)' % json.dumps(q)); self.call('Input.insertText', text=text)
        if enter is None:
            enter = r['sent'] = bool(re.search(r'(?i)search|find|query|look for|খুঁজ|খোঁজ', r['name']))
        if enter:
            was = self.at(); self.key('Enter', 13, '\r'); time.sleep(0.15); self.moved(was, 3); self.settle()
        return r

    def tick(self, n, on):
        if self.js('__bongo.on(%d)' % n) == on:
            return
        q, r = self.spot(n)
        if r['free']:
            self.mouse(r['x'], r['y']); time.sleep(0.08)
        if self.js('__bongo.on(%d)' % n) != on:
            self.js('__bongo.press(%d)' % n); time.sleep(0.08)
        if self.js('__bongo.on(%d)' % n) != on:
            raise Bad('"%s" could not be %s.' % (r['name'], 'ticked' if on else 'cleared'))

    def put(self, f, v):                            # one field of a form -> what stands there now, in words
        n, k, name, ty = f['n'], f['k'], f['name'].strip(' :*') or 'the box', f.get('type')
        if f.get('pass'):
            raise Bad('"%s" is a password box: you type that yourself.' % name)
        if k == 'group':
            self.tick(f['ns'][f['opts'].index(v)], True); return '%s: %s' % (name, v) if f['name'] else v
        if k in ('checkbox', 'switch'):
            self.tick(n, v); return '%s: %s' % (name, 'ticked' if v else 'not ticked')
        if k == 'list':
            for i in range(12):                     # its lines may still be on their way (a country was chosen, the towns come)
                r = self.js('__bongo.pick(%d, %s)' % (n, json.dumps(v)))
                if r:
                    return '%s: %s' % (name, r)
                time.sleep(0.25)
            raise Bad('"%s" has no "%s".' % (name, v))
        if k == 'open':
            q, r = self.spot(n); self.mouse(r['x'], r['y']); o = 0
            for i in range(12):
                time.sleep(0.2); o = self.js('__bongo.option(%s)' % json.dumps(v))
                if o:
                    break
            if not o:
                self.key('Escape', 27); raise Bad('"%s" has no "%s".' % (name, v))
            q, r = self.spot(o); self.mouse(r['x'], r['y']); time.sleep(0.25); return '%s: %s' % (name, r['name'] or v)
        w = {'date': iso_date, 'month': lambda s: (iso_date(s) or iso_date('1 ' + s) or '')[:7], 'time': clock24, 'number': lambda s: re.sub(r'[^\d.\-]', '', digits(s)), 'tel': digits}.get(ty, lambda s: s)(v)
        if not w:
            raise Bad('"%s" is not a %s for "%s".' % (v, ty, name))
        if k == 'slider' or ty in ('date', 'month', 'week', 'time', 'datetime-local', 'color', 'range'):
            r = self.js('__bongo.put(%d, %s)' % (n, json.dumps(digits(w)))); return '%s: %s' % (name, v if r else '(empty)')
        q, r = self.spot(n); self.mouse(r['x'], r['y']); self.js('__bongo.clear(%d)' % n); self.call('Input.insertText', text=w)
        if f.get('auto'):                           # suggestions open below it: the line that says the same is taken
            for i in range(5):
                time.sleep(0.2); o = self.js('__bongo.option(%s)' % json.dumps(w))
                if o:
                    q, r = self.spot(o); self.mouse(r['x'], r['y']); time.sleep(0.15); break
        return '%s: %s' % (name, w)

    def fill(self, order, show=False):              # -> (what was filled in, what was not possible or fits nowhere, what is still empty but needed)
        self.attach(); self.acting(); fs = self.js('__bongo.form()') or []
        if not fs:
            raise Bad('There is no form on this page: no box, list or tick mark was found.')
        todo, miss = understand(order, fs); did = []; no = ['"%s" fits none of the boxes' % m for m in miss]
        if not todo:
            raise Bad('No box here fits "%s". The page has: %s.' % (order[:80], ', '.join(x['name'] or x['alt'] for x in questions(fs) if x['name'] or x['alt'])[:300]))
        for f, v in todo:
            try:
                if show:
                    self.show(f['ns'][f['opts'].index(v)] if f['k'] == 'group' else f['n'], 'Click here' if isinstance(v, bool) or f['k'] == 'group' else '%s: %s' % ('Choose' if f['k'] in ('list', 'open') else 'Write', v)); did.append(f['name'])
                else:
                    did.append(self.put(f, v))
            except Bad as e:
                again = next((x for x in questions(self.js('__bongo.form()') or []) if (x['k'], x['name'], x['alt']) == (f['k'], f['name'], f['alt'])), None) if 'number' in str(e) else None      # the page was drawn anew
                try:
                    if not again:
                        raise
                    did.append(self.put(again, v))
                except Bad as x:
                    no.append(str(x).rstrip('.'))
        self.settle(2, 0.25); now = questions(self.js('__bongo.form()') or [])
        left = [f['name'].strip(' :*') or f['alt'] for f in now if f['need'] and not f.get('pass') and (not f['on'] if f['k'] in ('checkbox', 'switch') else not f['val'] and f['k'] in ('box', 'list', 'group'))]
        no += ['"%s": %s' % (f['name'], f['bad']) for f in now if f.get('bad') and any(f['name'] == g['name'] for g, _v in todo)]
        return did, no, left

    def key(self, name, code, text=''):
        self.acting(); a = dict(key=name, code=name, windowsVirtualKeyCode=code, nativeVirtualKeyCode=code)
        self.call('Input.dispatchKeyEvent', type='keyDown', **a, **({'text': text} if text else {})); self.call('Input.dispatchKeyEvent', type='keyUp', **a)

    def scroll(self, how='down'):
        self.attach(); self.js({'top': 'scrollTo(0, 0)', 'end': 'scrollTo(0, 1e9)', 'up': 'scrollBy({top: -innerHeight * 0.85, behavior: "instant"})'}.get(how, 'scrollBy({top: innerHeight * 0.85, behavior: "instant"})')); time.sleep(0.5)

    def go(self, url):                              # in the tab in front; Freedom is opened when it is closed
        if not re.match(r'^(https?|file)://', url):
            url = 'https://' + url
        try:
            t = self.attach(); mine = self.mine()
            if t['targetId'] not in mine and not re.match(r'about:|chrome://|chrome-search:|chrome-extension://|$', t['url']):      # what the user reads stays: the job gets a tab of its own
                n = self.call('Target.createTarget', url='about:blank')['targetId']; self.mine(mine + [n])
                self.attach(next((p for p in self.pages() if p['targetId'] == n), {'targetId': n, 'url': '', 'title': ''}))
            elif t['targetId'] not in mine:
                self.mine(mine + [t['targetId']])
            self.acting(); r = self.call('Page.navigate', _t=30, url=url)
            if r.get('errorText'):
                raise Bad('The page did not open: %s' % r['errorText'])
            end = time.monotonic() + 20             # the old page stays until the new one answers
            while r.get('loaderId') and time.monotonic() < end and self.call('Page.getFrameTree')['frameTree']['frame'].get('loaderId') != r['loaderId']:
                time.sleep(0.1)
        except Bad as e:
            if 'Freedom' not in str(e) and 'No page' not in str(e):
                raise
            desk('web ' + url)
            for _ in range(60):
                time.sleep(0.25)
                try:
                    if any(p['url'].startswith(('http', 'file')) for p in self.pages()):
                        self.attach(); break
                except Bad:
                    pass
            else:
                raise Bad('Freedom did not open.')
        self.settle(15)

    def mine(self, new=None):                       # the tabs that belong to the AI's work in this chat
        try:
            if new is None:
                with open(MINE) as f:
                    return f.read().split()
            os.makedirs(os.path.dirname(MINE), exist_ok=True)
            with open(MINE, 'w') as f:
                f.write('\n'.join(new[-40:]))
        except OSError:
            pass
        return new or []

    def back(self):
        self.attach(); h = self.call('Page.getNavigationHistory')
        if h['currentIndex'] < 1:
            raise Bad('There is no earlier page.')
        self.call('Page.navigateToHistoryEntry', entryId=h['entries'][h['currentIndex'] - 1]['id']); self.settle()

    def tabs(self):
        f = self.front()['targetId']; return [('%d%s %s (%s)' % (i + 1, ' *' if t['targetId'] == f else '', t['title'][:70] or 'New tab', t['url'][:80])) for i, t in enumerate(self.pages())]

    def tab(self, n):
        ts = self.pages()
        if not 1 <= n <= len(ts):
            raise Bad('There is no tab %d.' % n)
        self.call('Target.activateTarget', targetId=ts[n - 1]['targetId']); self.attach(ts[n - 1])

    def shut(self):                                 # close the tab in front
        self.call('Target.closeTarget', targetId=self.front()['targetId']); self.ses = self.tid = ''


def main(a):                                        # by hand: python3 bongo_web.py look | open URL | click 12 | type 5 "words" [enter] | tabs ...
    w = Web(); c, t0 = (a or ['look'])[0], time.monotonic()
    if c == 'look': print(w.look(int(a[1]) if len(a) > 1 else 2600))
    elif c == 'all': print(w.look(20000, True))
    elif c == 'text': print(w.text())
    elif c == 'open': w.go(a[1]); print(w.look())
    elif c == 'click': r = w.click(a[1]); print('clicked', r['role'], r['name']); print(w.look())
    elif c == 'type': r = w.type(a[1], a[2], a[3:] == ['enter']); print('typed into', r['name']); print(w.look())
    elif c == 'scroll': w.scroll(*a[1:2]); print(w.look())
    elif c == 'back': w.back(); print(w.look())
    elif c == 'form':
        w.attach()
        for f in questions(w.js('__bongo.form()')): print(f['n'], f['k'], repr(f['name']), '|', f['alt'], '|', f['type'], '|', f['val'], '|', ' / '.join(f['opts'])[:200], '| ticked' if f['on'] else '', '| needed' if f['need'] else '')
    elif c == 'fill':
        for t, l in zip(('Filled in', 'Not possible', 'Still empty, but needed'), w.fill(a[1])): print('%s: %s' % (t, '; '.join(l) or '-'))
    elif c == 'tabs': print('\n'.join(w.tabs()))
    elif c == 'tab': w.tab(int(a[1])); print(w.look())
    print('(%.2f s)' % (time.monotonic() - t0)); w.close()


if __name__ == '__main__':
    import sys
    try:
        main(sys.argv[1:])
    except Bad as e:
        print('not possible:', e)
