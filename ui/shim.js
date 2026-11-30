// Standalone stand-in for the host bridge. The editor talks only to window.orchestra; inside
// Orchestra the host provides it (plugin spec 7), and running alone this file does, over the
// engine's local HTTP server.
if (!window.orchestra) {
  const handlers = {}
  let source = null

  const listen = (event) => {
    source ??= new EventSource('/events')
    source.addEventListener(event, (e) => {
      const data = JSON.parse(e.data)
      for (const cb of handlers[event] || []) cb(data)
    })
  }

  let nextId = 0
  window.orchestra = {
    getContext: async () => ({ standalone: true }),
    engine: {
      async call(method, params = {}) {
        const res = await fetch('/rpc', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ jsonrpc: '2.0', id: ++nextId, method, params })
        })
        const msg = await res.json()
        if (msg.error) throw Object.assign(new Error(msg.error.message), { code: msg.error.code })
        return msg.result
      },
      on(event, cb) {
        if (!handlers[event]) {
          handlers[event] = []
          listen(event)
        }
        handlers[event].push(cb)
      }
    },
    // a project file (a take, the video, an output) as a URL the page can load
    fileUrl: (path) => '/files/' + path.split('/').map(encodeURIComponent).join('/'),
    // a sound from one of the user's libraries (outside the project), for previewing
    libraryUrl: (lib, entry) => `/library/${encodeURIComponent(lib)}/${encodeURIComponent(entry)}`,
    setStatus: (text) => {
      document.title = text ? `${text} · Audio generator` : 'Audio generator'
    },
    requestApproval: async ({ title, body }) => window.confirm(body ? `${title}\n\n${body}` : title),
    onThemeChange: () => {}
  }
}
