#!/usr/bin/env node
// One-time pairing: shows a QR code to scan from WhatsApp on your phone
// (Settings > Linked devices > Link a device), then saves the login keys.
//   npm run login                       QR code login
//   npm run login -- --phone 9198XXXXXXXX   pairing-code login (no QR), number with country code
import qrcode from 'qrcode-terminal'
import { AUTH_DIR, connect, state } from './wa.js'

const phoneArg = process.argv.indexOf('--phone')
const phone = phoneArg > -1 ? process.argv[phoneArg + 1]?.replace(/\D/g, '') : null
let codeRequested = false

console.log(`Login keys will be saved in: ${AUTH_DIR}\n`)

await connect({
  async onQR(qr) {
    if (phone) {
      if (codeRequested) return
      codeRequested = true
      const code = await state.sock.requestPairingCode(phone)
      console.log(`On your phone: WhatsApp > Settings > Linked devices > Link a device > "Link with phone number instead"`)
      console.log(`Enter this code: ${code}\n`)
      return
    }
    console.clear()
    console.log('Scan this with WhatsApp on your phone: Settings > Linked devices > Link a device\n')
    qrcode.generate(qr, { small: true })
  },
  onOpen() {
    console.log(`\nLogged in as ${state.me?.name || ''} (${state.me?.id}).`)
    console.log('Waiting a few seconds for recent chats to sync...')
    setTimeout(() => {
      console.log('Done. You can close this and start Claude.')
      process.exit(0)
    }, 15000)
  },
  onLoggedOut() {
    console.error(`WhatsApp rejected the login. Delete ${AUTH_DIR} and run "npm run login" again.`)
    process.exit(1)
  },
})
