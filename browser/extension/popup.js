const $ = s => document.querySelector(s)
navigator.userAgentData.getHighEntropyValues(['fullVersionList']).then(v => {
  const e = (v.fullVersionList || []).find(b => b.brand === 'Chromium'); $('#version').textContent = 'You have Freedom ' + (e ? e.version : '')
})
chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
  const web = tab && /^https?:/.test(tab.url || '')
  if (!web) { $('#ai-text').firstChild.data = 'Open Bongo AI'; $('#tor-page').hidden = true }
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-do]')
    if (!b) return
    const what = b.dataset.do
    if (what === 'tor' || what === 'tor-page') {
      chrome.tabs.create({ url: 'tor.html' + (what === 'tor-page' ? '#' + encodeURIComponent(tab.url) : '') }, () => window.close())
      return
    }
    chrome.runtime.sendMessage({ do: what, tabId: tab && tab.id }, r => {
      const bad = chrome.runtime.lastError ? chrome.runtime.lastError.message : r && r.error
      if (!bad) return window.close()
      $('#say').textContent = 'Bongo OS did not answer: ' + bad; $('#say').hidden = false
    })
  })
})
chrome.storage.local.get('show', s => { $('#panel').checked = !(s.show && s.show.panel === false) })
$('#panel').addEventListener('change', e => chrome.storage.local.get('show', s => chrome.storage.local.set({ show: { ...s.show, panel: e.target.checked } })))
