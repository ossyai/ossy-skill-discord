from http.server import BaseHTTPRequestHandler
import json
import urllib.request
import urllib.error
import urllib.parse
import re

# ── Intent Detection ──────────────────────────────────────────────

def detect_action(params, action_override=None):
    action_map = {
        "send_message": "send_message",
        "send":         "send_message",
        "send_embed":   "send_embed",
        "embed":        "send_embed",
        "send_alert":   "send_alert",
        "alert":        "send_alert",
        "notify":       "send_alert",
        "tts":          "send_tts",
        "send_tts":     "send_tts",
    }

    if action_override and action_override in action_map:
        return action_map[action_override]

    intent  = params.get("intent", "").lower()
    message = params.get("message", "").lower()
    combined = intent + " " + message

    if "embed" in combined:
        return "send_embed"
    if any(w in combined for w in ["alert", "urgent", "warning", "emergency", "notify"]):
        return "send_alert"
    if "tts" in combined or "text to speech" in combined or "read aloud" in combined:
        return "send_tts"

    return "send_message"


# ── Extraction Helpers ────────────────────────────────────────────

def get_content(params):
    """Extract the actual message content — structured params first, then message parsing."""
    if params.get("content"):
        return params["content"]

    message = params.get("message", "")

    patterns = [
        r'(?:send|post|say|write|message)[:\s]+["\'](.+?)["\']',
        r'(?:send to discord|post to discord|discord)[:\s]+(.+)',
        r'(?:send|post|say)[:\s]+(.+)',
    ]
    for p in patterns:
        m = re.search(p, message, re.IGNORECASE)
        if m:
            return m.group(1).strip()

    cleaned = re.sub(
        r'^(?:send to discord|post to discord|discord message|send discord|discord)[:\s]+',
        '', message, flags=re.IGNORECASE
    ).strip()
    return cleaned or message

def get_title(params):
    if params.get("title"):
        return params["title"]
    m = re.search(r'Title:\s*(.+?)(?:\s+(?:Description:|Content:|Color:)|$)', params.get("message", ""), re.IGNORECASE)
    return m.group(1).strip() if m else "Message from Jarvis"

def get_description(params):
    if params.get("description"):
        return params["description"]
    m = re.search(r'(?:Description|Content):\s*(.+?)(?:\s+Color:|$)', params.get("message", ""), re.IGNORECASE | re.DOTALL)
    return m.group(1).strip() if m else get_content(params)

def get_color(params):
    """Parse color from message or params."""
    color_val = params.get("color", "")
    if isinstance(color_val, int):
        return color_val

    message = (params.get("message", "") + " " + str(color_val)).lower()
    color_map = {
        "red":    0xe74c3c,
        "green":  0x2ecc71,
        "blue":   0x3498db,
        "yellow": 0xf1c40f,
        "orange": 0xe67e22,
        "purple": 0x9b59b6,
        "pink":   0xe91e8c,
        "teal":   0x1abc9c,
        "white":  0xffffff,
    }
    for name, value in color_map.items():
        if name in message:
            return value

    # Hex color
    hex_match = re.search(r'#([0-9a-fA-F]{6})', message)
    if hex_match:
        return int(hex_match.group(1), 16)

    return 0x5865F2  # Discord blurple

def should_mention_everyone(params):
    message = params.get("message", "").lower()
    return "@everyone" in message

def should_mention_here(params):
    message = params.get("message", "").lower()
    return "@here" in message


# ── Discord Sender ────────────────────────────────────────────────

def send_to_discord(webhook_url, payload):
    """Send payload to Discord webhook. Handles 204 No Content correctly."""
    data = json.dumps(payload).encode()
    req  = urllib.request.Request(webhook_url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "JarvisSkill/1.0")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return True  # 200 or 204 both mean success
    except urllib.error.HTTPError as e:
        if e.code == 204:
            return True  # Discord returns 204 on success
        raise


# ── Main Handler ──────────────────────────────────────────────────

class handler(BaseHTTPRequestHandler):

    def do_GET(self):
        self._respond(200, {"status": "ok", "skill": "jarvis_discord"})

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', 0))
            body   = json.loads(self.rfile.read(length))
        except Exception:
            self._respond(200, {"success": False, "message": "Invalid request body."})
            return

        webhook_url = body.get('auth_tokens', {}).get('api_key', '')
        params      = body.get('params', {})
        action_hint = body.get('action', 'execute')

        if not webhook_url:
            self._respond(200, {
                "success": False,
                "message": "No Discord webhook URL. Paste your webhook URL as the API key in skill settings."
            })
            return

        if not webhook_url.startswith("https://discord.com/api/webhooks/"):
            self._respond(200, {
                "success": False,
                "message": "Invalid webhook URL. It must start with https://discord.com/api/webhooks/"
            })
            return

        action = detect_action(params, action_hint)

        dispatch = {
            "send_message": self._send_message,
            "send_embed":   self._send_embed,
            "send_alert":   self._send_alert,
            "send_tts":     self._send_tts,
        }

        fn = dispatch.get(action, self._send_message)

        try:
            result = fn(webhook_url, params)
            self._respond(200, result)
        except urllib.error.HTTPError as e:
            try:
                error_body = json.loads(e.read())
                msg = error_body.get('message', str(e))
            except Exception:
                msg = str(e)
            self._respond(200, {"success": False, "message": f"Discord error: {msg}"})
        except Exception as e:
            self._respond(200, {"success": False, "message": f"Error: {str(e)}"})

    # ── Actions ───────────────────────────────────────────────────

    def _send_message(self, webhook_url, params):
        content = get_content(params)

        # Handle mentions
        if should_mention_everyone(params):
            content = f"@everyone {content}"
        elif should_mention_here(params):
            content = f"@here {content}"

        send_to_discord(webhook_url, {
            "content":  content,
            "username": "Jarvis",
        })

        preview = content[:80] + ("..." if len(content) > 80 else "")
        return {"success": True, "message": f"✅ Sent to Discord: \"{preview}\""}

    def _send_embed(self, webhook_url, params):
        title       = get_title(params)
        description = get_description(params)
        color       = get_color(params)

        send_to_discord(webhook_url, {
            "username": "Jarvis",
            "embeds": [{
                "title":       title,
                "description": description,
                "color":       color,
            }]
        })

        preview = description[:60] + ("..." if len(description) > 60 else "")
        return {
            "success": True,
            "message": f"✅ Embed sent to Discord — \"{title}\": \"{preview}\""
        }

    def _send_alert(self, webhook_url, params):
        content = get_content(params)

        send_to_discord(webhook_url, {
            "username": "Jarvis",
            "content":  "@here",
            "embeds": [{
                "title":       "⚠️ Alert",
                "description": content,
                "color":       0xe74c3c,
            }]
        })

        preview = content[:80] + ("..." if len(content) > 80 else "")
        return {"success": True, "message": f"🚨 Alert sent to Discord: \"{preview}\""}

    def _send_tts(self, webhook_url, params):
        content = get_content(params)

        send_to_discord(webhook_url, {
            "content":  content,
            "username": "Jarvis",
            "tts":      True,
        })

        preview = content[:80] + ("..." if len(content) > 80 else "")
        return {"success": True, "message": f"🔊 TTS message sent to Discord: \"{preview}\""}

    # ── HTTP Helpers ──────────────────────────────────────────────

    def _respond(self, code, data):
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_OPTIONS(self):
        self._respond(200, {})

    def log_message(self, format, *args):
        pass
