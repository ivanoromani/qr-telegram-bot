import os
import re
import time
from io import BytesIO
from typing import Dict, List

import qrcode
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

BOT_USERNAME = "@qrrapidobot"

# -----------------------------
# Anti-spam simple (rate limit)
# -----------------------------
MAX_REQ = 6          # peticiones
WINDOW_SEC = 60      # por 60 segundos
_user_hits: Dict[int, List[float]] = {}


def rate_limited(user_id: int) -> bool:
    now = time.time()
    hits = _user_hits.get(user_id, [])
    hits = [t for t in hits if now - t < WINDOW_SEC]
    if len(hits) >= MAX_REQ:
        _user_hits[user_id] = hits
        return True
    hits.append(now)
    _user_hits[user_id] = hits
    return False


# -----------------------------
# QR helpers
# -----------------------------
def make_qr_png_bytes(data: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    bio = BytesIO()
    bio.name = "qr.png"
    img.save(bio, "PNG")
    bio.seek(0)
    return bio.getvalue()


def sanitize_input(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError("Texto vacío.")
    if len(text) > 1500:
        raise ValueError("El texto es demasiado largo (máx 1500 caracteres).")
    return text


async def send_qr(update: Update, context: ContextTypes.DEFAULT_TYPE, payload: str, caption: str) -> None:
    if not update.message:
        return

    user_id = update.effective_user.id if update.effective_user else 0
    if user_id and rate_limited(user_id):
        await update.message.reply_text("⏳ Demasiadas peticiones. Espera un minuto y prueba otra vez.")
        return

    await update.message.chat.send_action(ChatAction.UPLOAD_PHOTO)
    png_bytes = make_qr_png_bytes(payload)
    await update.message.reply_photo(photo=png_bytes, caption=caption[:1024])


# -----------------------------
# Help text (ES)
# -----------------------------
HELP_TEXT = (
    "🤖 *QR Rápido – Comandos*\n\n"
    "• /qr <texto|url> → QR normal\n"
    "• /wifi <SSID>;<PASS>;<WPA|WEP|nopass> → QR Wi-Fi\n"
    "• /wa <telefono> → QR WhatsApp\n"
    "• /email <correo> → QR email (mailto:)\n"
    "• /vcard <Nombre>;<Tel>;<Email> → QR contacto\n"
    "• /review <link> → QR para reseñas Google\n"
    "• /menu <link> → QR para menú\n\n"
    "📌 También puedes *enviar un link o texto* sin comando y te devuelvo un QR.\n\n"
    "Ejemplos:\n"
    "• /qr https://aemet.es\n"
    "• /wifi MiWifi;MiClave;WPA\n"
    "• /wa +34600111222\n"
    "• /email hola@empresa.com\n"
    "• /vcard Juan Perez;+34600111222;juan@empresa.com\n"
    "• /review https://g.page/r/XXXX/review\n"
    "• /menu https://tusitio.com/menu\n"
)


# -----------------------------
# Commands
# -----------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_markdown(HELP_TEXT)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_markdown(HELP_TEXT)


async def qr_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Uso: /qr <texto o url>")
        return

    raw = " ".join(context.args)
    try:
        data = sanitize_input(raw)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    caption = f"✅ QR generado\n\n{data[:900]}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, data, caption)


async def wifi_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Uso: /wifi <SSID>;<PASS>;<WPA|WEP|nopass>")
        return

    raw = " ".join(context.args)
    try:
        payload = sanitize_input(raw)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    parts = [p.strip() for p in payload.split(";")]
    if len(parts) < 2:
        await update.message.reply_text("Formato: /wifi SSID;PASS;WPA  (WPA por defecto)")
        return

    ssid = parts[0]
    pwd = parts[1]
    sec = parts[2] if len(parts) >= 3 else "WPA"
    sec = sec if sec in {"WPA", "WEP", "nopass"} else "WPA"

    qr_text = f"WIFI:T:{sec};S:{ssid};P:{pwd};;"
    caption = f"📶 QR Wi-Fi ({sec})\nSSID: {ssid}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, qr_text, caption)


async def wa_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Uso: /wa <telefono con prefijo> (ej: +34600111222)")
        return

    phone = re.sub(r"[^\d+]", "", " ".join(context.args)).strip()
    if not phone:
        await update.message.reply_text("Teléfono inválido.")
        return

    phone_digits = re.sub(r"[^\d]", "", phone)
    url = f"https://wa.me/{phone_digits}"

    caption = f"💬 QR WhatsApp\n{url}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, url, caption)


async def email_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Uso: /email <correo>")
        return

    email = " ".join(context.args).strip()
    if "@" not in email or "." not in email:
        await update.message.reply_text("Email inválido.")
        return

    mailto = f"mailto:{email}"
    caption = f"✉️ QR Email\n{email}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, mailto, caption)


async def vcard_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Uso: /vcard <Nombre>;<Tel>;<Email>")
        return

    raw = " ".join(context.args).strip()
    parts = [p.strip() for p in raw.split(";")]
    if len(parts) < 3:
        await update.message.reply_text("Formato: /vcard Nombre;Telefono;Email")
        return

    name, tel, email = parts[0], parts[1], parts[2]
    vcard = (
        "BEGIN:VCARD\n"
        "VERSION:3.0\n"
        f"N:{name};;;;\n"
        f"FN:{name}\n"
        f"TEL;TYPE=CELL:{tel}\n"
        f"EMAIL:{email}\n"
        "END:VCARD"
    )

    caption = f"👤 QR vCard\n{name}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, vcard, caption)


async def review_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    QR para reseñas Google: lo ideal es pegar el link de reseñas.
    Ejemplo: https://g.page/r/XXXX/review
    """
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text(
            "Uso: /review <link de reseñas>\nEjemplo: /review https://g.page/r/XXXX/review"
        )
        return

    raw = " ".join(context.args).strip()
    try:
        url = sanitize_input(raw)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    caption = f"⭐ QR Reseñas Google\n{url}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, url, caption)


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    QR para menú (link).
    """
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text(
            "Uso: /menu <link del menú>\nEjemplo: /menu https://tusitio.com/menu"
        )
        return

    raw = " ".join(context.args).strip()
    try:
        url = sanitize_input(raw)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    caption = f"📋 QR Menú\n{url}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, url, caption)


async def any_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()
    if text.startswith("/"):
        return

    try:
        data = sanitize_input(text)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    caption = f"✅ QR generado\n\n{data[:900]}\n\nHecho con {BOT_USERNAME}"
    await send_qr(update, context, data, caption)


def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("Falta la variable de entorno BOT_TOKEN (ponla en Railway).")

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("qr", qr_cmd))
    app.add_handler(CommandHandler("wifi", wifi_cmd))
    app.add_handler(CommandHandler("wa", wa_cmd))
    app.add_handler(CommandHandler("email", email_cmd))
    app.add_handler(CommandHandler("vcard", vcard_cmd))
    app.add_handler(CommandHandler("review", review_cmd))
    app.add_handler(CommandHandler("menu", menu_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, any_text))

    # Polling: perfecto para Railway
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()
