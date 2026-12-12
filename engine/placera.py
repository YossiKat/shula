"""Placera – הרשמה, קוד אימות ודיווח שלבים מהפלאגין. כותב לגיליון "Halo Space – נרשמים".
נתיבים ציבוריים (בלי כניסה למטה): GET /placera, POST /placera/register, /placera/verify, /placera/event.
חייב להיות מוגדר PLACERA_SECRET (או HQ_SECRET) — ממנו נגזר קוד האימות של כל מייל.
הכתיבה לגיליון דורשת הרשאת Sheets בחשבון הגוגל הראשי (היום יש רק drive.readonly); בלי זה ההרשמה
מחזירה saved=false ולא מדמה הצלחה."""
import hashlib
import hmac
import logging
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

import hq

log = logging.getLogger("shula.placera")
router = APIRouter()

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
STEPS = set(hq.PLA_STEPS) | {"גרסה"}
_hits: dict = {}


def _secret() -> bytes:
    s = os.environ.get("PLACERA_SECRET") or os.environ.get("HQ_SECRET") or ""
    if not s:
        raise RuntimeError("PLACERA_SECRET לא מוגדר")
    return s.encode()


def make_code(email: str) -> str:
    d = hmac.new(_secret(), email.strip().lower().encode(), hashlib.sha256).digest()
    return f"{int.from_bytes(d[:4], 'big') % 1_000_000:06d}"


def code_ok(email: str, code: str) -> bool:
    return bool(EMAIL_RE.match(email or "")) and hmac.compare_digest(make_code(email), (code or "").strip())


def _limited(request: Request, limit: int = 20) -> bool:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()
    now = time.time()
    hits = [t for t in _hits.get(ip, []) if now - t < 3600]
    hits.append(now)
    _hits[ip] = hits
    return len(hits) > limit


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Jerusalem")).strftime("%Y-%m-%d %H:%M")


def _sheets():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    import google_auth
    env = google_auth.ACCOUNTS[google_auth.MAIN]["env"]
    # בלי scopes: ההרשאות שכבר ניתנו נשמרות ולא שוברים את שאר הכלים של שולה
    creds = Credentials(token=None, refresh_token=os.environ[env], token_uri=google_auth.TOKEN_URI,
                        client_id=os.environ["GOOGLE_CLIENT_ID"], client_secret=os.environ["GOOGLE_CLIENT_SECRET"])
    return build("sheets", "v4", credentials=creds, cache_discovery=False)


def append_row(tab: str, row: list) -> bool:
    try:
        _sheets().spreadsheets().values().append(
            spreadsheetId=hq.PLACERA_SHEET_ID, range=f"{tab}!A1", valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS", body={"values": [row]}).execute()
        hq._PLA["t"] = 0.0  # שיתעדכן במטה בבקשה הבאה
        return True
    except Exception:
        log.exception("placera sheet write failed (tab=%s)", tab)
        return False


def _clean(v, n=120) -> str:
    return re.sub(r"[\r\n\t=+@]+", " ", str(v or "")).strip()[:n]  # בלי נוסחאות בגיליון


async def _json(request: Request) -> dict:
    try:
        d = await request.json()
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


@router.post("/placera/register")
async def register(request: Request):
    if _limited(request):
        return JSONResponse({"ok": False, "error": "יותר מדי ניסיונות, נסו שוב מאוחר יותר"}, status_code=429)
    d = await _json(request)
    email = str(d.get("email", "")).strip().lower()
    if not EMAIL_RE.match(email):
        return JSONResponse({"ok": False, "error": "כתובת המייל לא תקינה"}, status_code=400)
    name, source = _clean(d.get("name")), _clean(d.get("source")) or "אתר"
    code, when = make_code(email), _now()
    saved = append_row("נרשמים", [when, name, email, "", source, code])
    if saved:
        append_row("אירועים", [when, email, "נרשם", source])
    return JSONResponse({"ok": True, "saved": saved, "code": code,
                         "demo_url": os.environ.get("PLACERA_DEMO_URL", "")})


@router.post("/placera/verify")
async def verify(request: Request):
    """הפלאגין שולח מייל+קוד. מורשה (בטבלת מורשים) = גרסה מלאה, אחרת דמו."""
    if _limited(request, 60):
        return JSONResponse({"ok": False}, status_code=429)
    d = await _json(request)
    email = str(d.get("email", "")).strip().lower()
    if not code_ok(email, str(d.get("code", ""))):
        return JSONResponse({"ok": False, "level": "none"}, status_code=401)
    approved = {a["email"].lower() for a in hq.placera().get("approved", [])}
    return JSONResponse({"ok": True, "level": "full" if email in approved else "demo"})


@router.post("/placera/event")
async def event(request: Request):
    if _limited(request, 120):
        return JSONResponse({"ok": False}, status_code=429)
    d = await _json(request)
    email, step = str(d.get("email", "")).strip().lower(), str(d.get("step", "")).strip()
    if not code_ok(email, str(d.get("code", ""))):
        return JSONResponse({"ok": False}, status_code=401)
    if step not in STEPS:
        return JSONResponse({"ok": False, "error": "שלב לא מוכר"}, status_code=400)
    return JSONResponse({"ok": True, "saved": append_row("אירועים", [_now(), email, step, _clean(d.get("details"), 200)])})


PAGE = """<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Placera – הרשמה</title><style>body{font:17px system-ui;max-width:460px;margin:8vh auto;padding:0 16px;color:#1b1b1f}
input,button{width:100%;padding:12px;margin:6px 0;font:inherit;border-radius:10px;border:1px solid #bbb;box-sizing:border-box}
button{background:#1b1b1f;color:#fff;border:0}#out{margin-top:16px;line-height:1.7}.code{font-size:30px;letter-spacing:4px;font-weight:700}</style>
<h1>Placera</h1><p>הרשמה חינמית. אחריה תקבלו קוד להפעלת הפלאגין (בלי הרשמה: גרסת דמו מוגבלת).</p>
<form id="f"><input name="name" placeholder="שם" autocomplete="name"><input name="email" type="email" required placeholder="מייל" autocomplete="email"><button>להרשמה</button></form>
<div id="out"></div><script>
f.onsubmit=async e=>{e.preventDefault();out.textContent='רגע...';
const r=await fetch('/placera/register',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({name:f.name.value,email:f.email.value,source:'אתר'})});
const j=await r.json();out.textContent='';
if(!j.ok){out.textContent=j.error||'משהו השתבש';return}
const c=document.createElement('div');c.className='code';c.textContent=j.code;
const p=document.createElement('p');p.textContent='הקוד שלכם (שמרו אותו). בהתקנה הזינו את המייל ואת הקוד.';out.append(p,c);
if(j.demo_url&&/^https:/.test(j.demo_url)){const a=document.createElement('a');a.href=j.demo_url;a.textContent='הורדת הדמו';out.append(a)}
if(!j.saved){const w=document.createElement('p');w.textContent='שימו לב: ההרשמה עוד לא נרשמה אצלנו, נסו שוב מאוחר יותר.';out.append(w)}};
</script></html>"""


@router.get("/placera", response_class=HTMLResponse)
def page():
    return HTMLResponse(PAGE)
