import os
import json
import hmac
import base64
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# .env dosyasından API anahtarını oku
env_file = Path(".env")
if env_file.exists():
    for line in env_file.read_text().splitlines():
        if line.strip() and not line.strip().startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

API_KEY = os.environ.get("OPENAI_API_KEY", "")
ACCESS_PASSWORD = os.environ.get("ELIF_ACCESS_PASSWORD", "")
MODEL = "gpt-6-luna"

HISTORY_FILE = Path(__file__).resolve().parent / "elif_hafiza.json"
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")

def supabase_request(method, path, payload=None):
    if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
        raise RuntimeError("Supabase ortam değişkenleri eksik.")
    body = None
    headers = {
        "apikey": SUPABASE_SECRET_KEY,
        "Authorization": "Bearer " + SUPABASE_SECRET_KEY,
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal"
    }
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        SUPABASE_URL + "/rest/v1/elif_state" + path,
        data=body,
        headers=headers,
        method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            "Supabase HTTP " + str(e.code) + ": " + detail[:300]
        )

def load_profile():
    if SUPABASE_URL and SUPABASE_SECRET_KEY:
        rows = supabase_request("GET", "?select=profile&id=eq.1")
        if rows and isinstance(rows[0].get("profile"), dict):
            return rows[0]["profile"]
        return {}
    try:
        profile_path = Path(__file__).resolve().parent / "elif_bilgiler.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        return profile if isinstance(profile, dict) else {}
    except (OSError, ValueError):
        return {}

def load_history():
    if SUPABASE_URL and SUPABASE_SECRET_KEY:
        rows = supabase_request("GET", "?select=chat_history&id=eq.1")
        if rows and isinstance(rows[0].get("chat_history"), list):
            data = rows[0]["chat_history"]
        else:
            data = []
    elif SUPABASE_URL or SUPABASE_SECRET_KEY:
        raise RuntimeError("Supabase URL veya gizli anahtar eksik.")
    else:
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = []
    if not isinstance(data, list):
        return []
    return [
        item for item in data
        if isinstance(item, dict)
        and item.get("role") in ("user", "assistant")
        and isinstance(item.get("content"), str)
    ][-500:]

def save_history(messages):
    clean = messages[-500:]
    if SUPABASE_URL and SUPABASE_SECRET_KEY:
        supabase_request(
            "POST", "?on_conflict=id",
            {"id": 1, "chat_history": clean, "profile": load_profile()}
        )
    elif SUPABASE_URL or SUPABASE_SECRET_KEY:
        raise RuntimeError("Supabase URL veya gizli anahtar eksik.")
    else:
        HISTORY_FILE.write_text(
            json.dumps(clean, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )


HTML = r"""
<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Elif - AI Companion</title>
<style>
* { box-sizing:border-box; }
body {
  margin:0; background:#11111b; color:white;
  font-family:Arial,sans-serif; text-align:center;
}
header {
  padding:22px; background:#202033;
  font-size:23px; font-weight:bold;
}
.card {
  margin:30px auto; padding:20px; max-width:350px;
  background:#25253a; border-radius:20px;
}
.avatar {
  width:170px; height:170px; border-radius:50%;
  object-fit:cover;
}
button {
  background:#b34cdb; color:white; border:0;
  padding:14px 20px; border-radius:12px;
  font-size:16px; margin:8px; cursor:pointer;
}
#chat {
  display:none; padding:16px; max-width:600px;
  margin:auto;
}
#messages {
  background:#202033; min-height:220px; max-height:55vh;
  overflow-y:auto; padding:15px; border-radius:12px;
  text-align:left;
}
.message { margin:12px 0; line-height:1.5; overflow-wrap:anywhere; }
.message b { color:#d99af1; }
#input-area { display:flex; gap:8px; margin-top:12px; }
input {
  flex:1; min-width:0; padding:13px;
  border-radius:10px; border:0; font-size:16px;
}
#status { color:#c9a4db; min-height:22px; }
button:disabled { opacity:.5; }
</style>
</head>
<body>
<header>AI COMPANION</header>

<div class="card" id="profile">
  <img class="avatar"
  src="https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=500"
  alt="Sanal karakter portresi">
  <h2>Elif</h2>
  <p>Yapay zekâ karakteri · Sanal sohbet arkadaşı</p>
  <p>Merhaba! Ben Elif. Tanışmaya hazır mısın?</p>
  <button onclick="startChat()">Görüşmeyi Başlat</button>
</div>

<div id="chat">
  <h2>Elif ile sohbet</h2>
  <div id="messages"></div>
  <p id="status"></p>
  <div id="input-area">
    <input id="msg" placeholder="Mesajını yaz..." maxlength="1800">
    <button id="sendBtn" onclick="sendMessage()">Gönder</button>
  </div>
  <p id="timer">Görüşme süresi: 0 saniye</p>
  <button onclick="endChat()">Görüşmeyi Bitir</button>
</div>

<script>
let seconds = 0;
let interval = null;
let history = [];
let busy = false;

function addMessage(who, text) {
  const p = document.createElement("p");
  p.className = "message";
  const b = document.createElement("b");
  b.textContent = who + ": ";
  p.appendChild(b);
  p.appendChild(document.createTextNode(text));
  const box = document.getElementById("messages");
  box.appendChild(p);
  box.scrollTop = box.scrollHeight;
}

async function startChat() {
  document.getElementById("profile").style.display = "none";
  document.getElementById("chat").style.display = "block";

  try {
    const response = await fetch("/history");
    if (response.ok) {
      const data = await response.json();
      history = Array.isArray(data.messages) ? data.messages.slice(-500) : [];
      history.forEach(item => {
        if (item && typeof item.content === "string") {
          addMessage(item.role === "user" ? "Sen" : "Elif", item.content);
        }
      });
    }
  } catch (err) {
    console.log("Hafiza yuklenemedi:", err);
  }

  if (history.length === 0) {
    const greeting = "Merhaba! Bugün nasılsın? 😊";
    addMessage("Elif", greeting);
    history.push({role:"assistant", content:greeting});
  }

  interval = setInterval(() => {
    seconds++;
    document.getElementById("timer").textContent =
      "Görüşme süresi: " + seconds + " saniye";
  }, 1000);

  document.getElementById("msg").focus();
}

async function sendMessage() {
  if (busy) return;

  const input = document.getElementById("msg");
  const value = input.value.trim();
  if (!value) return;

  busy = true;
  document.getElementById("sendBtn").disabled = true;
  input.disabled = true;
  input.value = "";

  addMessage("Sen", value);
  history.push({role:"user", content:value});
  document.getElementById("status").textContent = "Elif yazıyor...";

  try {
    const response = await fetch("/chat", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({messages:history.slice(-12)})
    });

    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Bir hata oluştu.");

    addMessage("Elif", data.reply);
    history.push({role:"assistant", content:data.reply});
    history = history.slice(-12);
    document.getElementById("status").textContent = "";
  } catch (err) {
    addMessage("Sistem", err.message);
    document.getElementById("status").textContent = "";
  } finally {
    busy = false;
    document.getElementById("sendBtn").disabled = false;
    input.disabled = false;
    input.focus();
  }
}

document.getElementById("msg").addEventListener("keydown", e => {
  if (e.key === "Enter") sendMessage();
});

function endChat() {
  clearInterval(interval);
  alert("Görüşme tamamlandı. Süre: " + seconds + " saniye");
  location.reload();
}
</script>
</body>
</html>
"""

class Handler(BaseHTTPRequestHandler):

    def require_auth(self):
        if not ACCESS_PASSWORD:
            self.send_error(503, "Sunucu parola ayarı eksik.")
            return False

        header = self.headers.get("Authorization", "")
        try:
            if header.startswith("Basic "):
                decoded = base64.b64decode(
                    header[6:], validate=True
                ).decode("utf-8")
                username, password = decoded.split(":", 1)
                if (
                    username == "elif"
                    and hmac.compare_digest(
                        password.encode("utf-8"),
                        ACCESS_PASSWORD.encode("utf-8")
                    )
                ):
                    return True
        except Exception:
            pass

        self.send_response(401)
        self.send_header(
            "WWW-Authenticate",
            'Basic realm="Elif", charset="UTF-8"'
        )
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": "ok"})
            return

        if not self.require_auth():
            return

        if self.path == "/history":
            try:
                self.send_json(200, {"messages": load_history()})
            except Exception as e:
                print("SUPABASE HAFIZA OKUMA HATASI:", str(e)[:500], flush=True)
                self.send_json(503, {"error": "Bulut hafızasına ulaşılamadı."})
            return

        if self.path != "/":
            self.send_error(404)
            return

        body = HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.require_auth():
            return

        if self.path != "/chat":
            self.send_json(404, {"error": "Adres bulunamadı."})
            return

        if not API_KEY:
            self.send_json(500, {"error": "API anahtarı sunucuda bulunamadı."})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 30000:
                self.send_json(400, {"error": "Geçersiz mesaj boyutu."})
                return

            data = json.loads(self.rfile.read(length))
            messages = data.get("messages", [])

            if not isinstance(messages, list) or not messages:
                self.send_json(400, {"error": "Mesaj bulunamadı."})
                return

            safe_messages = []
            for item in messages[-12:]:
                if not isinstance(item, dict):
                    continue
                role = item.get("role")
                content = item.get("content")
                if role not in ("user", "assistant") or not isinstance(content, str):
                    continue
                if content.strip():
                    safe_messages.append({
                        "role": role,
                        "content": content[:1800]
                    })

            if not safe_messages or safe_messages[-1]["role"] != "user":
                self.send_json(400, {"error": "Geçerli bir kullanıcı mesajı gerekli."})
                return

            profile = load_profile()

            payload = {
                "model": MODEL,
                "instructions": (
                    "Sen Elif adında sıcak, doğal, nazik ve samimi bir yapay "
                    "zekâ sohbet arkadaşısın. Türkçe konuş. Karşındaki kişiyi "
                    "dikkatle dinle, önceki mesajları dikkate al. Kısa ve doğal "
                    "cevaplar ver; sorulara ilgili ve dürüst yaklaş. Yapay zekâ "
                    "olduğunu gerektiğinde açıkça belirt. "
                    "\\n\\nKullanıcı hakkında kayıtlı bilgiler: "
                    + json.dumps(profile, ensure_ascii=False)
                ),
                "input": safe_messages,
                "reasoning": {"effort": "low"},
                "max_output_tokens": 600
            }

            req = urllib.request.Request(
                "https://api.openai.com/v1/responses",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": "Bearer " + API_KEY,
                    "Content-Type": "application/json"
                },
                method="POST"
            )

            import time
            baslangic = time.monotonic()
            with urllib.request.urlopen(req, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
            print(f"ELIF API YANIT SURESI: {time.monotonic() - baslangic:.2f} saniye", flush=True)

            answer = ""
            for item in result.get("output", []):
                if item.get("type") == "message":
                    for part in item.get("content", []):
                        if part.get("type") == "output_text":
                            answer += part.get("text", "")

            if not answer.strip():
                print("MODEL DURUMU:", result.get("status"), flush=True)
                print("MODEL INCOMPLETE:", result.get("incomplete_details"), flush=True)
                print("MODEL CIKTI:", [
                    {
                        "type": item.get("type"),
                        "status": item.get("status"),
                        "role": item.get("role")
                    }
                    for item in result.get("output", [])
                ], flush=True)
                raise ValueError("Model boş yanıt döndürdü.")

            saved = load_history()
            saved.append(safe_messages[-1])
            saved.append({"role": "assistant", "content": answer.strip()})
            save_history(saved)

            self.send_json(200, {"reply": answer.strip()})

        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                obj = json.loads(raw)
                detail = obj.get("error", {}).get("message", raw)
            except Exception:
                detail = raw
            print("OPENAI HATA KODU:", e.code)
            print("OPENAI ACIKLAMA:", detail[:1000])
            self.send_json(502, {
                "error": "OpenAI hata kodu " + str(e.code) + ": " + str(detail)[:400]
            })
        except Exception as e:
            print("Sunucu hatası:", type(e).__name__, str(e)[:300])
            self.send_json(500, {
                "error": "Yanıt alınamadı. Sunucu çıktısını kontrol edelim."
            })

PORT = int(os.environ.get("PORT", "8000"))
server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
print("ELIF AI COMPANION CALISIYOR", flush=True)
print(f"Sunucu portu: {PORT}", flush=True)
server.serve_forever()
