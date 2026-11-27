"""
AI TEST BOT — SERVER (Render/Railway) uchun webhook versiyasi
==============================================================
Bepul serverda ishga tushirish:
  1. github.com da yangi repo oching, shu faylni bot.py nomi bilan yuklang
  2. Ayni faylni requirements.txt nomi bilan ham yuklang (papkada ikkala fayl bo'lsin)
  3. dashboard.render.com -> New -> Web Service -> repoga ulang
  4. Environment Variables ga qo'shing:
       BOT_TOKEN           = BotFather tokeni
       OPENROUTER_API_KEY  = sk-or-... kaliti
  5. Deploy bosing — done!

Fayl local'da ham polling bilan ishlaydi (BOT_TOKEN kifoya).
Serverda WEBHOOK avtomatik yoqiladi (RENDER_EXTERNAL_URL mavjud bo'lsa).
"""

import json
import logging
import os
import sys

from openai import AsyncOpenAI
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

# ================== SOZLAMALAR ==================
TOKEN = os.getenv("BOT_TOKEN", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")

MODEL = "google/gemini-2.0-flash-exp:free"  # Groq uchun: "llama-3.3-70b-versatile"
BASE_URL = "https://openrouter.ai/api/v1"   # Groq uchun: "https://api.groq.com/openai/v1"

FANLAR = [
    "Matematika", "Fizika", "Kimyo", "Biologiya",
    "Tarix", "Geografiya", "Ona tili", "Ingliz tili",
    "Informatika", "Huquq asoslari",
]

FAN_TANLASH, SAVOL_JAVOB = range(2)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

client = AsyncOpenAI(base_url=BASE_URL, api_key=OPENROUTER_API_KEY)


# ================== AI ==================
async def ai_savol_yarat(fan: str, qiyinlik: str, oldingi_mavzular: list) -> dict:
    mavzu_qatori = ", ".join(oldingi_mavzular[-5:]) if oldingi_mavzular else "yo'q"
    prompt = f"""Sen O'zbekiston maktab/universitet darajasidagi tajribali o'qituvchisan.
"{fan}" fanidan {qiyinlik} darajadagi BITTA yopiq tipdagi test savoli tuz.
Oldingi savollar mavzulari (ularni TAKRORLAMA): {mavzu_qatori}.

FAQAT quyidagi JSON formatida javob ber, boshqa hech narsa yozma:
{{
  "savol": "savol matni",
  "variantlar": ["A) ...", "B) ...", "C) ...", "D) ..."],
  "togri_index": 0,
  "izoh": "to'g'ri javob qisqa tushuntirishi",
  "mavzu": "savol tegib kelgan mavzu nomi"
}}
togri_index: 0=A, 1=B, 2=C, 3=D. Savol o'zbek tilida bo'lsin."""

    resp = await client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=1.0,
        max_tokens=600,
    )
    matn = resp.choices[0].message.content.strip()
    if "```" in matn:
        matn = matn.split("```")[1]
        if matn.startswith("json"):
            matn = matn[4:]
    return json.loads(matn)


async def ai_javob_tekshir(fan, savol, togri_javob, izoh,
                           foydalanuvchi_javobi, togri_mi) -> str:
    holat = "TO'G'RI ✅" if togri_mi else "NOTO'G'RI ❌"
    prompt = f"""Fan: {fan}
Savol: {savol}
To'g'ri javob: {togri_javob}
Tushuntirish: {izoh}
Foydalanuvchi javobi: {foydalanuvchi_javobi}

Foydalanuvchi javobi {holat}. 2-3 gapdan iborat do'stona izoh yoz:
- to'g'ri bo'lsa: qisqa rag'bat + chuqurlashtirish uchun maslahat
- noto'g'ri bo'lsa: qaysi qismda xato qilgan bo'lishi mumkinligi va mavzuni qanday o'rganish kerakligi
Faqat izoh yoz. O'zbek tilida."""
    resp = await client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=300,
    )
    return resp.choices[0].message.content.strip()


# ================== HANDLERLAR ==================
def fan_klaviaturasi() -> InlineKeyboardMarkup:
    tugmalar, row = [], []
    for fan in FANLAR:
        row.append(InlineKeyboardButton(fan, callback_data=f"fan:{fan}"))
        if len(row) == 2:
            tugmalar.append(row)
            row = []
    if row:
        tugmalar.append(row)
    return InlineKeyboardMarkup(tugmalar)


async def fan_tanlash_korsat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "📚 *Mock imtihon botiga xush kelibsiz!*\n\n"
        "Biron bir fanni tanlang — AI sizga darajangizga mos savollar "
        "beradi va har bir javobni tushuntiradi.",
        parse_mode="Markdown",
        reply_markup=fan_klaviaturasi(),
    )
    return FAN_TANLASH


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await fan_tanlash_korsat(update, context)


async def fan_tanlandi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    fan = query.data.split(":", 1)[1]
    context.user_data.update(fan=fan, ball=0, savollar_soni=0, mavzular=[])

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🟢 Oson", callback_data="qiy:Oson"),
         InlineKeyboardButton("🟡 O'rta", callback_data="qiy:O'rta"),
         InlineKeyboardButton("🔴 Qiyin", callback_data="qiy:Qiyin")],
        [InlineKeyboardButton("🔄 Boshqa fan", callback_data="back")],
    ])
    await query.edit_message_text(
        f"✅ Fan: *{fan}*\n\nQiyinlik darajasini tanlang:",
        parse_mode="Markdown", reply_markup=kb,
    )
    return SAVOL_JAVOB


async def savol_yubor(update: Update, context: ContextTypes.DEFAULT_TYPE,
                      query=None):
    fan = context.user_data["fan"]
    qiyinlik = context.user_data.get("qiyinlik", "O'rta")

    try:
        savol_obj = await ai_savol_yarat(
            fan, qiyinlik, context.user_data.get("mavzular", []))
    except Exception as e:
        logger.error(f"AI xatosi: {e}")
        xabar = "⚠️ Savol yaratishda xatolik. Qaytadan urinib ko'ring."
        if query:
            await query.edit_message_text(xabar)
        else:
            await update.effective_message.reply_text(xabar)
        return SAVOL_JAVOB

    context.user_data["joriy_savol"] = savol_obj
    mavzu = savol_obj.get("mavzu", "noma'lum")
    context.user_data.setdefault("mavzular", []).append(mavzu)

    raqam = context.user_data["savollar_soni"] + 1
    ball = context.user_data["ball"]
    matn = (
        f"*{fan}* | {qiyinlik} | №{raqam}\n"
        f"Mavzu: _{mavzu}_\n"
        f"🏆 Ball: {ball}/{raqam - 1}\n\n"
        f"*Savol:* {savol_obj['savol']}\n\n"
        + "\n".join(savol_obj["variantlar"])
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("A", callback_data="javob:0"),
        InlineKeyboardButton("B", callback_data="javob:1"),
        InlineKeyboardButton("C", callback_data="javob:2"),
        InlineKeyboardButton("D", callback_data="javob:3"),
    ]])
    if query:
        await query.edit_message_text(matn, parse_mode="Markdown", reply_markup=kb)
    else:
        await update.effective_message.reply_text(
            matn, parse_mode="Markdown", reply_markup=kb)
    return SAVOL_JAVOB


async def qiyinlik_tanlandi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["qiyinlik"] = query.data.split(":", 1)[1]
    return await savol_yubor(update, context, query=query)


async def keyingi_savol(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer()
        return await savol_yubor(update, context, query=query)
    # /next komandasi orqali
    return await savol_yubor(update, context)


async def javob_qabul(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    savol_obj = context.user_data.get("joriy_savol")
    if not savol_obj:
        await query.edit_message_text("Avval savol oling: /next yoki /start")
        return SAVOL_JAVOB

    tanlangan = int(query.data.split(":")[1])
    togri_index = savol_obj["togri_index"]
    togri_mi = tanlangan == togri_index

    context.user_data["savollar_soni"] += 1
    if togri_mi:
        context.user_data["ball"] += 1

    huruf = "ABCD"[tanlangan]
    togri_huruf = "ABCD"[togri_index]
    foydalanuvchi_javobi = savol_obj["variantlar"][tanlangan]
    togri_javob = savol_obj["variantlar"][togri_index]

    try:
        ai_izoh = await ai_javob_tekshir(
            context.user_data["fan"], savol_obj["savol"], togri_javob,
            savol_obj.get("izoh", ""), foydalanuvchi_javobi, togri_mi)
    except Exception:
        ai_izoh = savol_obj.get("izoh", "")

    natija = (
        f"{'✅ TO\'G\'RI!' if togri_mi else '❌ NOTO\'G\'RI'}\n\n"
        f"Sizning javobingiz: {huruf}) — "
        f"{'to\'g\'ri' if togri_mi else f'to\'g\'risi {togri_huruf})'}\n"
        f"To'g'ri javob: {togri_javob}\n\n"
        f"💡 {ai_izoh}\n\n"
        f"🏆 Natija: {context.user_data['ball']}/{context.user_data['savollar_soni']}"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("➡️ Keyingi savol", callback_data="next")],
        [InlineKeyboardButton("🔄 Fan o'zgartirish", callback_data="back")],
    ])
    await query.edit_message_text(natija, reply_markup=kb)
    return SAVOL_JAVOB


async def statistika(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ball = context.user_data.get("ball", 0)
    soni = context.user_data.get("savollar_soni", 0)
    foiz = round(ball / soni * 100) if soni else 0
    baho = ("🏆 A'lo!" if foiz >= 85 else
            "👍 Yaxshi!" if foiz >= 65 else
            "📚 O'rtacha" if foiz >= 45 else
            "💪 Yana mashq qiling!")
    await update.message.reply_text(
        f"📊 *Statistikangiz*\n\nSavollar: {soni}\nTo'g'ri: {ball}\n"
        f"Ko'rsatkich: {foiz}%\n\n{baho}",
        parse_mode="Markdown")


async def orqaga(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    return await fan_tanlash_korsat(update, context)


async def bekor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Imtihon bekor qilindi. Qaytadan boshlash uchun /start bosing.")
    return ConversationHandler.END


# ================== ISHGA TUSHIRISH ==================
def main():
    if not TOKEN:
        print("XATO: BOT_TOKEN muhit o'zgaruvchisi yo'q!")
        sys.exit(1)

    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            CallbackQueryHandler(fan_tanlandi, pattern=r"^fan:"),
        ],
        states={
            FAN_TANLASH: [CallbackQueryHandler(fan_tanlandi, pattern=r"^fan:")],
            SAVOL_JAVOB: [
                CallbackQueryHandler(qiyinlik_tanlandi, pattern=r"^qiy:"),
                CallbackQueryHandler(javob_qabul, pattern=r"^javob:"),
                CallbackQueryHandler(keyingi_savol, pattern=r"^next"),
                CallbackQueryHandler(orqaga, pattern=r"^back"),
                CommandHandler("next", keyingi_savol),
                CommandHandler("stat", statistika),
            ],
        },
        fallbacks=[CommandHandler("start", start), CommandHandler("cancel", bekor)],
    )
    app.add_handler(conv)

    port = int(os.getenv("PORT", "8080"))
    external_url = os.getenv("RENDER_EXTERNAL_URL")  # Render avtomatik beradi

    if external_url:
        # ---- SERVER (Render) rejimi: webhook ----
        app.run_webhook(
            listen="0.0.0.0",
            port=port,
            url_path=TOKEN,
            webhook_url=f"{external_url}/{TOKEN}",
        )
    else:
        # ---- LOCAL rejimi: polling ----
        print("🤖 Bot polling rejimida ishga tushdi...")
        app.run_polling()


if __name__ == "__main__":
    main()
