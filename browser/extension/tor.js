/* the page that opens the Tor window: shows Tor's progress, then goes away */
const $ = s => document.querySelector(s)
let want = ''
try { want = decodeURIComponent(location.hash.slice(1)) } catch (e) { want = location.hash.slice(1) }
if (want) $('#what').textContent = want[0] === '?' ? 'Search: ' + want.slice(1) : want

const port = chrome.runtime.connect({ name: 'tor-state' })
port.onMessage.addListener(({ tor }) => {
  if (tor.state === 'starting') { $('#bar i').style.width = Math.max(3, tor.progress) + '%'; $('#say').textContent = 'Connecting to Tor: ' + tor.progress + '% (the first time takes about a minute)' }
  if (tor.state === 'ready') { $('#bar i').style.width = '100%'; $('#say').textContent = 'Connected. The window opens...' }
})
function start () {
  $('#again').hidden = true; $('#say').textContent = 'Starting Tor...'; $('#say').style.color = ''
  chrome.runtime.sendMessage({ do: 'tor-open', url: want }, r => {
    const bad = chrome.runtime.lastError ? chrome.runtime.lastError.message : r && r.error
    if (!bad) return chrome.tabs.getCurrent(t => { if (history.length > 1) history.back(); else chrome.tabs.remove(t.id) })
    $('#say').textContent = bad; $('#say').style.color = 'var(--bad)'; $('#again').hidden = false
  })
}
$('#again').addEventListener('click', start)
if (top === self) start()                                              // never from inside another site's page
