# WhatsApp for Claude (Baileys MCP server)

Lets Claude Desktop or Claude Code on **your own computer** read your WhatsApp chats and send messages.
It logs in as a WhatsApp "linked device" using [Baileys](https://github.com/WhiskeySockets/Baileys).

> **Read first**
> - Baileys is unofficial. WhatsApp can ban numbers that use it. Prefer a secondary number over your main or business one.
> - Login keys are saved in `~/.whatsapp-mcp/` (outside this repo). Anyone with that folder can read and send your messages. Never commit or share it.
> - To revoke access at any time: phone → WhatsApp → Settings → Linked devices → log out the "Mac OS / Desktop" device.

## Tools Claude gets

| Tool | What it does |
|---|---|
| `whatsapp_status` | Shows whether it is connected and as whom |
| `list_chats` | Recent chats and groups with their last message |
| `get_messages` | Recent messages from one chat (by number, name or JID) |
| `send_message` | Sends a text to a number (with country code, e.g. `919812345678`), contact/group name, or JID |

Only messages synced at login or received while the server runs are readable (it keeps the last 300 per chat).

## Setup (once)

Needs Node.js 20 or newer.

```bash
cd whatsapp-mcp
npm install
npm run login
```

Scan the QR code with your phone: WhatsApp → Settings → Linked devices → Link a device.
Without a camera, use a pairing code instead: `npm run login -- --phone 919812345678`.

### Add it to Claude Code

```bash
claude mcp add whatsapp --scope user -- node /FULL/PATH/TO/whatsapp-mcp/index.js
```

### Or add it to Claude Desktop

Settings → Developer → Edit Config, then add inside `"mcpServers"`:

```json
"whatsapp": {
  "command": "node",
  "args": ["/FULL/PATH/TO/whatsapp-mcp/index.js"]
}
```

Restart Claude and ask: *"What are my latest WhatsApp chats?"*

## Settings

- `WHATSAPP_DATA_DIR`: where keys and the message cache live (default `~/.whatsapp-mcp`)
- `WHATSAPP_LOG_LEVEL`: Baileys log level on stderr (default `warn`)

## Troubleshooting

- **"not logged in"**: run `npm run login` again, then restart Claude.
- **Logged out / keeps failing**: delete `~/.whatsapp-mcp/auth` and log in again.
- Run only one copy at a time (for example, not Claude Desktop and Claude Code together), or WhatsApp will keep disconnecting both.
