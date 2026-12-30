/**
 * The Roster tab: the page of src/hermes_roster/roster.html in a sandboxed frame, which reaches
 * its Python API, the system browser and the clipboard only through the messages handled here.
 */
import { ROUTES_AREA, SandboxedFrame, SIDEBAR_NAV_AREA } from '@hermes/plugin-sdk'
import { useEffect, useRef, useState } from 'react'
import { jsx } from 'react/jsx-runtime'

const PATH = '/roster'

/** Answers one message of the page; any other message is ignored. */
async function answer(ctx, data, reply) {
  if (data?.type === 'roster:open' && /^https?:\/\//.test(data.url)) {
    ctx.os.openExternal(data.url)
  } else if (data?.type === 'roster:copy') {
    reply({ status: (await ctx.os.writeClipboard(String(data.text))) ? 200 : 500, body: {} })
  } else if (data?.type === 'roster:call' && String(data.path).startsWith('/api/')) {
    reply(await ctx.rest('/call', { method: 'POST', body: { method: data.method, path: data.path, body: data.body } }))
  }
}

function RosterPage({ ctx }) {
  const frame = useRef(null)
  const [html, setHtml] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    ctx.rest('/page').then(page => setHtml(page.html), e => setError(String(e?.message || e)))
  }, [ctx])

  useEffect(() => {
    const onMessage = event => {
      const page = frame.current?.contentWindow
      if (!page || event.source !== page) return
      const reply = result => page.postMessage({ type: 'roster:reply', id: event.data.id, ...result }, '*')
      answer(ctx, event.data, reply).catch(e => reply({ status: 502, body: { error: String(e?.message || e) } }))
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [ctx])

  if (error) {
    return jsx('p', { className: 'p-4', children: `Roster is unreachable: ${error}. Enable its backend with "hermes plugins enable roster", then restart the gateway.` })
  }
  return html && jsx(SandboxedFrame, {
    ref: frame,
    title: 'Hermes Roster',
    sandbox: 'allow-scripts allow-forms allow-downloads',
    src: `data:text/html;charset=utf-8,${encodeURIComponent(html)}`
  })
}

export default {
  id: 'roster',
  name: 'Roster',
  register(ctx) {
    ctx.registerMany([
      { id: 'page', area: ROUTES_AREA, title: 'Roster', data: { path: PATH }, render: () => jsx(RosterPage, { ctx }) },
      { id: 'nav', area: SIDEBAR_NAV_AREA, data: { path: PATH, label: 'Roster', codicon: 'organization' } }
    ])
  }
}
