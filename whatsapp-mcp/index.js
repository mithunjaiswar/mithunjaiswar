#!/usr/bin/env node
// MCP server exposing WhatsApp to Claude. Run `npm run login` once first.
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js'
import { z } from 'zod'
import { AUTH_DIR, connect, displayName, isLoggedIn, logger, recordSent, state, store } from './wa.js'

const server = new McpServer({ name: 'whatsapp', version: '1.0.0' })
const text = (t) => ({ content: [{ type: 'text', text: t }] })
const fail = (t) => ({ content: [{ type: 'text', text: t }], isError: true })
const fmtTime = (ts) => (ts ? new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 16) + 'Z' : '?')

function notReady() {
  if (state.status === 'connected') return null
  if (!isLoggedIn() || state.status === 'logged_out' || state.status === 'waiting_for_qr_scan')
    return `WhatsApp is not logged in. In a terminal, run "npm run login" in the whatsapp-mcp folder and scan the QR code, then restart Claude. (Keys folder: ${AUTH_DIR})`
  return `WhatsApp is ${state.status}${state.lastError ? ` (last error: ${state.lastError})` : ''}. Try again in a few seconds.`
}

// Turn a phone number, JID or chat/contact name into a JID.
async function resolveChat(to) {
  const q = to.trim()
  if (q.includes('@')) return { jid: q }
  const digits = q.replace(/[\s\-()+]/g, '')
  if (/^\d{7,15}$/.test(digits)) {
    const [res] = (await state.sock.onWhatsApp(digits)) || []
    if (!res?.exists) return { error: `${q} is not on WhatsApp. Use the full number with country code, e.g. 919812345678.` }
    return { jid: res.jid }
  }
  const needle = q.toLowerCase()
  const matches = new Map()
  for (const [jid, c] of Object.entries(store.chats)) if (c.name?.toLowerCase().includes(needle)) matches.set(jid, c.name)
  for (const [jid, name] of Object.entries(store.contacts)) if (name?.toLowerCase().includes(needle)) matches.set(jid, name)
  if (matches.size === 1) return { jid: [...matches.keys()][0] }
  if (matches.size === 0) return { error: `No chat or contact named "${q}" found. Use a phone number with country code, or list_chats to find it.` }
  const exact = [...matches].filter(([, n]) => n.toLowerCase() === needle)
  if (exact.length === 1) return { jid: exact[0][0] }
  return { error: `"${q}" matches several chats:\n` + [...matches].slice(0, 15).map(([j, n]) => `- ${n} (${j})`).join('\n') + '\nPass the exact JID.' }
}

server.registerTool(
  'whatsapp_status',
  { description: 'Check whether WhatsApp is connected and which account is logged in.', inputSchema: {} },
  async () => text(notReady() || `Connected as ${state.me?.name || ''} (${state.me?.id}). ${Object.keys(store.chats).length} chats cached.`),
)

server.registerTool(
  'list_chats',
  {
    description: 'List recent WhatsApp chats (people and groups), newest first, with the last message of each.',
    inputSchema: {
      limit: z.number().int().min(1).max(100).default(20).describe('How many chats to return'),
      query: z.string().optional().describe('Only chats whose name or number contains this text'),
    },
  },
  async ({ limit, query }) => {
    let rows = Object.entries(store.chats).filter(([jid]) => !jid.endsWith('@newsletter') && !jid.endsWith('@broadcast'))
    if (query) {
      const q = query.toLowerCase()
      rows = rows.filter(([jid]) => displayName(jid).toLowerCase().includes(q) || jid.includes(q))
    }
    rows.sort((a, b) => (b[1].lastTs || 0) - (a[1].lastTs || 0))
    if (!rows.length) return text((notReady() ? notReady() + '\n' : '') + 'No chats cached yet. New messages appear here as they arrive.')
    return text(
      rows
        .slice(0, limit)
        .map(([jid, c]) => {
          const last = c.messages.at(-1)
          const preview = last ? `${last.fromMe ? 'me' : last.senderName || displayName(last.sender)}: ${last.text.slice(0, 80)}` : ''
          return `- ${displayName(jid)}${jid.endsWith('@g.us') ? ' [group]' : ''} | ${jid} | ${fmtTime(c.lastTs)}${preview ? ` | ${preview}` : ''}`
        })
        .join('\n'),
    )
  },
)

server.registerTool(
  'get_messages',
  {
    description: 'Read recent messages from one WhatsApp chat. Only messages received or synced since login are available.',
    inputSchema: {
      chat: z.string().describe('Phone number with country code, chat JID, or contact/group name'),
      limit: z.number().int().min(1).max(300).default(30),
    },
  },
  async ({ chat, limit }) => {
    let jid = chat.includes('@') ? chat : null
    if (!jid) {
      if (state.status !== 'connected' && /^\+?[\d\s\-()]+$/.test(chat)) jid = chat.replace(/\D/g, '') + '@s.whatsapp.net'
      else {
        const r = await resolveChat(chat)
        if (r.error) return fail(r.error)
        jid = r.jid
      }
    }
    const c = store.chats[jid]
    if (!c?.messages.length) return text(`No messages cached for ${displayName(jid)} (${jid}).`)
    const isGroup = jid.endsWith('@g.us')
    return text(
      `Chat: ${displayName(jid)} (${jid})\n` +
        c.messages
          .slice(-limit)
          .map((m) => `[${fmtTime(m.ts)}] ${m.fromMe ? 'me' : isGroup ? m.senderName || displayName(m.sender) : displayName(jid)}: ${m.text}`)
          .join('\n'),
    )
  },
)

server.registerTool(
  'send_message',
  {
    description:
      'Send a WhatsApp text message. This really sends it from the user\'s account, so confirm the recipient and text with the user first.',
    inputSchema: {
      to: z.string().describe('Phone number with country code (e.g. 919812345678), chat JID, or exact contact/group name'),
      message: z.string().min(1).describe('Text to send'),
    },
  },
  async ({ to, message }) => {
    const nr = notReady()
    if (nr) return fail(nr)
    const r = await resolveChat(to)
    if (r.error) return fail(r.error)
    const sent = await state.sock.sendMessage(r.jid, { text: message })
    recordSent(r.jid, sent?.key?.id, message)
    return text(`Sent to ${displayName(r.jid)} (${r.jid}).`)
  },
)

await server.connect(new StdioServerTransport())

if (isLoggedIn()) {
  connect({ onLoggedOut: () => logger.error('WhatsApp logged this device out. Run "npm run login" again.') }).catch((e) => {
    state.status = 'error'
    state.lastError = e.message
    logger.error(e)
  })
} else {
  state.status = 'logged_out'
}
