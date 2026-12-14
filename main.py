"""
Photo Hub Bot
- Users browse photo previews for free.
- To download the original, they watch 2 ads inside a Telegram Mini App.
- After the 2nd ad, the bot sends the original file to their chat.
"""
import os, json, hmac, hashlib, asyncio
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (InlineKeyboardMarkup, InlineKeyboardButton,
                           WebAppInfo)
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

TOKEN = os.environ["BOT_TOKEN"]
WEBAPP_URL = os.environ.get("WEBAPP_URL", "https://rayannafis2026.github.io/photo-hub-bot/")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "https://rayannafis2026.github.io")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
ADS_REQUIRED = 2

bot = Bot(TOKEN)
dp = Dispatcher()

with open("photos.json", encoding="utf-8") as f:
    PHOTOS = json.load(f)

# ---------------- BOT ----------------
def gallery_keyboard():
    rows = [[InlineKeyboardButton(text=f"📷 {p['title']}", callback_data=f"view:{pid}")]
            for pid, p in PHOTOS.items()]
    return InlineKeyboardMarkup(inline_keyboard=rows)

@dp.message(CommandStart())
async def start(m):
    await m.answer(
        "👋 Welcome to <b>Photo Hub</b> 📸\n\n"
        "• Browse photos for free\n"
        f"• Watch {ADS_REQUIRED} short ads to download the original quality\n\n"
        "Choose a photo below:",
        parse_mode="HTML", reply_markup=gallery_keyboard())

@dp.message(Command("help"))
async def help_cmd(m):
    await m.answer("Use /start to open the gallery.\n"
                   f"Tap a photo, then press Download and watch {ADS_REQUIRED} ads to get the original file.")

@dp.callback_query(F.data.startswith("view:"))
async def view(c):
    pid = c.data.split(":")[1]
    if pid not in PHOTOS:
        await c.answer("Photo not found", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"⬇️ Download (watch {ADS_REQUIRED} ads)",
                              web_app=WebAppInfo(url=f"{WEBAPP_URL}?photo={pid}"))],
        [InlineKeyboardButton(text="🔙 Back to gallery", callback_data="gallery")],
    ])
    await c.message.answer_photo(PHOTOS[pid]["preview"],
                                 caption=f"📷 {PHOTOS[pid]['title']}\n\nWatch {ADS_REQUIRED} ads to unlock the original.",
                                 reply_markup=kb)
    await c.answer()

@dp.callback_query(F.data == "gallery")
async def back(c):
    await c.message.answer("Choose a photo:", reply_markup=gallery_keyboard())
    await c.answer()

# Admin only: send a photo (preview) or a file/document (original) to get its file_id
@dp.message(F.from_user.id == ADMIN_ID, F.photo | F.document)
async def get_file_id(m):
    kind = "PREVIEW (photo)" if m.photo else "ORIGINAL (file)"
    fid = m.photo[-1].file_id if m.photo else m.document.file_id
    await m.answer(f"{kind} file_id:\n<code>{fid}</code>", parse_mode="HTML")

# ---------------- API ----------------
sessions = {}   # (user_id, photo_id) -> ads watched (resets on restart)

def verify_init_data(init_data: str) -> dict:
    data = dict(parse_qsl(init_data))
    received = data.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, received):
        raise HTTPException(403, "Invalid initData")
    return json.loads(data["user"])

@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(dp.start_polling(bot))
    yield
    task.cancel()

app = FastAPI(lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[ALLOWED_ORIGIN],
                   allow_methods=["*"], allow_headers=["*"])

@app.get("/")
async def root():
    return {"status": "Photo Hub is running"}

@app.get("/health")
async def health():
    return {"ok": True}

@app.post("/api/ad-done")
async def ad_done(body: dict):
    user = verify_init_data(body["initData"])
    pid = str(body["photo"])
    if pid not in PHOTOS:
        raise HTTPException(404, "Photo not found")
    key = (user["id"], pid)
    sessions[key] = sessions.get(key, 0) + 1
    if sessions[key] >= ADS_REQUIRED:
        sessions.pop(key)
        await bot.send_document(user["id"], PHOTOS[pid]["original"],
                                caption="✅ Here is your photo. Enjoy! 📸")
        return {"ads_watched": ADS_REQUIRED, "completed": True}
    return {"ads_watched": sessions[key], "completed": False}
