// term.js - the laptop's terminal
'use strict'
let T, TF, TS
enter.term = () => {
  if (!T) {
    T = new Terminal({ fontFamily: 'Consolas, Menlo, "DejaVu Sans Mono", monospace', fontSize: 15, cursorBlink: true, scrollback: 5000, theme: { background: '#0c1526', foreground: '#ecf1fb', cursor: '#ffc552', selectionBackground: '#35507e', black: '#15213a', red: '#f0635a', green: '#2bbd8a', yellow: '#ffc552', blue: '#6ea4ff', magenta: '#c58cf0', cyan: '#4cc9d8', white: '#d5deef', brightBlack: '#7687a8', brightRed: '#ff8d85', brightGreen: '#5fdcae', brightYellow: '#ffdd94', brightBlue: '#9cc1ff', brightMagenta: '#dcb3fb', brightCyan: '#86e2ec', brightWhite: '#ffffff' } })
    TF = new FitAddon.FitAddon(); T.loadAddon(TF); T.open($('#tty')); const enc = new TextEncoder()
    T.onData(d => { if (TS?.readyState === 1) TS.send(enc.encode(d)); else if (d === '\r') dialT() }); T.onResize(z => { if (TS?.readyState === 1) TS.send(JSON.stringify({ Cols: z.cols, Rows: z.rows })) })
    T.attachCustomKeyEventHandler(e => {                              // Ctrl+C copies when something is chosen, Ctrl+V pastes: as in Windows
      if (e.type !== 'keydown' || !e.ctrlKey || e.altKey) return true
      if (e.code === 'KeyC' && (e.shiftKey || T.hasSelection())) { navigator.clipboard.writeText(T.getSelection()).catch(() => 0); T.clearSelection(); e.preventDefault(); return false }
      if (e.code === 'KeyV') return false
      return true
    })
  }
  TF.fit(); if (!TS) dialT(); T.focus()
}
function dialT() {
  if (st.status.state !== 'online') return T.write('\r\n\x1b[33mThe laptop is not connected. Press Enter to try again.\x1b[0m\r\n')
  const s = TS = new WebSocket(`ws://${location.host}/term?cols=${T.cols}&rows=${T.rows}`); s.binaryType = 'arraybuffer'
  s.onmessage = e => T.write(new Uint8Array(e.data)); s.onclose = e => { if (TS !== s) return; TS = null; T.write(e.reason === 'ended' ? '\r\n\x1b[90mEnded. Press Enter for a new one.\x1b[0m\r\n' : '\r\n\x1b[33mThe connection is gone. Press Enter to open the terminal again.\x1b[0m\r\n') }
}
addEventListener('resize', () => { if (view === 'term') TF?.fit() })
