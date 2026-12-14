// Shared WhatsApp (Baileys) connection and a small on-disk message store.
// Nothing here writes to stdout: the MCP server talks to Claude over stdout.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import pino from 'pino'
import makeWASocket, {
  Browsers,
  DisconnectReason,
  fetchLatestBaileysVersion,
  jidNormalizedUser,
  makeCacheableSignalKeyStore,
  useMultiFileAuthState,
} from '@whiskeysockets/baileys'

export const DATA_DIR = path.resolve(
  (process.env.WHATSAPP_DATA_DIR || path.join(os.homedir(), '.whatsapp-mcp')).replace(/^~(?=$|\/)/, os.homedir()),
)
export const AUTH_DIR = path.join(DATA_DIR, 'auth')
const STORE_FILE = path.join(DATA_DIR, 'store.json')
const MAX_PER_CHAT = 300

export const logger = pino({ level: process.env.WHATSAPP_LOG_LEVEL || 'warn' }, pino.destination(2))

// ---------- message store ----------
// chats: { [jid]: { name, lastTs, messages: [{ id, fromMe, sender, senderName, text, ts }] } }
export const store = { chats: {}, contacts: {} }
try {
  Object.assign(store, JSON.parse(fs.readFileSync(STORE_FILE, 'utf8')))
} catch {}

let saveTimer
function saveSoon() {
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => {
    fs.mkdirSync(DATA_DIR, { recursive: true, mode: 0o700 })
    fs.writeFileSync(STORE_FILE, JSON.stringify(store), { mode: 0o600 })
  }, 1000)
}

function chat(jid) {
  return (store.chats[jid] ||= { name: null, lastTs: 0, messages: [] })
}

function unwrap(m) {
  while (m) {
    const inner =
      m.ephemeralMessage?.message ||
      m.viewOnceMessage?.message ||
      m.viewOnceMessageV2?.message ||
      m.documentWithCaptionMessage?.message ||
      m.editedMessage?.message
    if (!inner) return m
    m = inner
  }
  return m
}

export function messageText(message) {
  const m = unwrap(message)
  if (!m) return null
  if (m.conversation) return m.conversation
  if (m.extendedTextMessage?.text) return m.extendedTextMessage.text
  for (const [kind, label] of [
    ['imageMessage', 'image'],
    ['videoMessage', 'video'],
    ['documentMessage', 'document'],
    ['audioMessage', 'audio'],
    ['stickerMessage', 'sticker'],
    ['contactMessage', 'contact'],
    ['locationMessage', 'location'],
    ['pollCreationMessage', 'poll'],
    ['pollCreationMessageV3', 'poll'],
  ]) {
    if (m[kind]) {
      const extra = m[kind].caption || m[kind].fileName || m[kind].name || m[kind].displayName || ''
      return `[${label}]${extra ? ' ' + extra : ''}`
    }
  }
  if (m.reactionMessage) return null // reactions are noise in a transcript
  if (m.protocolMessage || m.senderKeyDistributionMessage) return null
  return '[unsupported message]'
}

function addMessage(msg) {
  const jid = msg.key?.remoteJid
  if (!jid || jid === 'status@broadcast') return
  const text = messageText(msg.message)
  if (text == null) return
  const c = chat(jid)
  if (c.messages.some((x) => x.id === msg.key.id)) return
  const ts = Number(msg.messageTimestamp || 0)
  const sender = msg.key.fromMe ? 'me' : msg.key.participant || jid
  if (!msg.key.fromMe && msg.pushName) {
    store.contacts[sender] ||= msg.pushName
    if (!jid.endsWith('@g.us') && !c.name) c.name = msg.pushName
  }
  c.messages.push({ id: msg.key.id, fromMe: !!msg.key.fromMe, sender, senderName: msg.pushName || null, text, ts })
  c.messages.sort((a, b) => a.ts - b.ts)
  if (c.messages.length > MAX_PER_CHAT) c.messages.splice(0, c.messages.length - MAX_PER_CHAT)
  c.lastTs = Math.max(c.lastTs, ts)
}

export function recordSent(jid, id, text) {
  addMessage({ key: { remoteJid: jid, fromMe: true, id }, message: { conversation: text }, messageTimestamp: Math.floor(Date.now() / 1000) })
  saveSoon()
}

function bindStore(ev) {
  ev.on('messaging-history.set', ({ chats = [], contacts = [], messages = [] }) => {
    for (const c of chats) {
      const x = chat(c.id)
      if (c.name) x.name = c.name
      x.lastTs = Math.max(x.lastTs, Number(c.conversationTimestamp || 0))
    }
    for (const ct of contacts) if (ct.id && (ct.name || ct.notify)) store.contacts[ct.id] = ct.name || ct.notify
    for (const m of messages) addMessage(m)
    saveSoon()
  })
  ev.on('chats.upsert', (chats) => {
    for (const c of chats) if (c.name) chat(c.id).name = c.name
    saveSoon()
  })
  ev.on('contacts.upsert', (contacts) => {
    for (const ct of contacts) if (ct.id && (ct.name || ct.notify)) store.contacts[ct.id] = ct.name || ct.notify
    saveSoon()
  })
  ev.on('groups.update', (groups) => {
    for (const g of groups) if (g.id && g.subject) chat(g.id).name = g.subject
    saveSoon()
  })
  ev.on('messages.upsert', ({ messages }) => {
    for (const m of messages) addMessage(m)
    saveSoon()
  })
}

export function displayName(jid) {
  return store.chats[jid]?.name || store.contacts[jid] || jid.split('@')[0]
}

// ---------- connection ----------
export const state = { sock: null, status: 'disconnected', lastError: null, me: null }

/**
 * Connect to WhatsApp, reconnecting on drops.
 * opts.onQR(qr): called with a pairing QR string when not logged in.
 * opts.onOpen(): called each time the connection opens.
 * opts.onLoggedOut(): called if WhatsApp says this device was logged out.
 */
export async function connect(opts = {}) {
  fs.mkdirSync(AUTH_DIR, { recursive: true, mode: 0o700 })
  const { state: auth, saveCreds } = await useMultiFileAuthState(AUTH_DIR)
  let version
  try {
    ;({ version } = await fetchLatestBaileysVersion())
  } catch {}

  const sock = makeWASocket({
    version,
    logger,
    auth: { creds: auth.creds, keys: makeCacheableSignalKeyStore(auth.keys, logger) },
    browser: Browsers.macOS('Desktop'),
    syncFullHistory: false,
    markOnlineOnConnect: false,
  })
  state.sock = sock
  state.status = 'connecting'
  bindStore(sock.ev)
  sock.ev.on('creds.update', saveCreds)

  sock.ev.on('connection.update', ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      state.status = 'waiting_for_qr_scan'
      opts.onQR?.(qr)
    }
    if (connection === 'open') {
      state.status = 'connected'
      state.lastError = null
      state.me = sock.user ? { id: jidNormalizedUser(sock.user.id), name: sock.user.name || null } : null
      opts.onOpen?.()
    }
    if (connection === 'close') {
      const code = lastDisconnect?.error?.output?.statusCode
      state.lastError = lastDisconnect?.error?.message || String(code)
      if (code === DisconnectReason.loggedOut) {
        state.status = 'logged_out'
        opts.onLoggedOut?.()
        return
      }
      state.status = 'reconnecting'
      setTimeout(() => connect(opts).catch((e) => logger.error(e)), code === DisconnectReason.restartRequired ? 0 : 3000)
    }
  })
  return sock
}

export function isLoggedIn() {
  try {
    return !!JSON.parse(fs.readFileSync(path.join(AUTH_DIR, 'creds.json'), 'utf8')).registered
  } catch {
    return false
  }
}
