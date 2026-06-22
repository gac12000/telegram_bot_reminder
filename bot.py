import os
import json
import asyncio
import logging
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
import pytz

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
DATA_FILE = "reminders.json"
DEFAULT_TZ = "Europe/Madrid"

# ── Conversation states ───────────────────────────────────────────────────────
(
    WAITING_REMINDER_TEXT,
    WAITING_REMINDER_DATE,
    WAITING_REMINDER_TIME,
    WAITING_REPEAT_CHOICE,
    WAITING_QUICK_TEXT,
    WAITING_NOTE_TEXT,
    WAITING_NOTE_TITLE,
    WAITING_COUNTDOWN_NAME,
    WAITING_COUNTDOWN_DATE,
) = range(9)

# ── Data helpers ──────────────────────────────────────────────────────────────
def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {}

def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def get_user(data, user_id):
    uid = str(user_id)
    if uid not in data:
        data[uid] = {"reminders": [], "notes": [], "countdowns": [], "timezone": DEFAULT_TZ}
    return data[uid]

def next_id(items):
    if not items:
        return 1
    return max(item["id"] for item in items) + 1

# ── Scheduler ─────────────────────────────────────────────────────────────────
scheduler = AsyncIOScheduler()

async def fire_reminder(bot, user_id, reminder_id):
    data = load_data()
    user = get_user(data, user_id)
    reminder = next((r for r in user["reminders"] if r["id"] == reminder_id), None)
    if not reminder:
        return

    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))
    now_str = datetime.now(tz).strftime("%d/%m/%Y %H:%M")

    text = (
        f"🔔 *¡Recordatorio!*\n\n"
        f"📝 {reminder['text']}\n\n"
        f"🕐 {now_str}"
    )

    repeat = reminder.get("repeat")
    if repeat:
        intervals = {"1d": 1, "3d": 3, "5d": 5, "7d": 7}
        days = intervals.get(repeat, 1)
        next_dt_str = reminder.get("next_fire")
        if next_dt_str:
            next_dt = datetime.fromisoformat(next_dt_str)
            new_next = next_dt + timedelta(days=days)
            reminder["next_fire"] = new_next.isoformat()
            save_data(data)
            scheduler.add_job(
                fire_reminder,
                trigger=DateTrigger(run_date=new_next),
                args=[bot, user_id, reminder_id],
                id=f"reminder_{user_id}_{reminder_id}_next",
                replace_existing=True
            )
        text += f"\n\n🔁 _Próximo recordatorio en {days} día(s)_"
    else:
        # One-shot: mark as done
        reminder["done"] = True
        save_data(data)

    keyboard = [[InlineKeyboardButton("✅ Marcar como hecho", callback_data=f"done_{reminder_id}")]]
    await bot.send_message(
        chat_id=user_id,
        text=text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def fire_countdown_alert(bot, user_id, countdown_id):
    data = load_data()
    user = get_user(data, user_id)
    cd = next((c for c in user["countdowns"] if c["id"] == countdown_id), None)
    if not cd:
        return
    target = datetime.fromisoformat(cd["target_date"])
    now = datetime.now()
    diff = target - now
    days_left = diff.days
    await bot.send_message(
        chat_id=user_id,
        text=f"📅 *Cuenta atrás: {cd['name']}*\n\n⏳ Quedan *{days_left} días*\n📆 Fecha: {target.strftime('%d/%m/%Y')}",
        parse_mode="Markdown"
    )

def schedule_reminder(bot, user_id, reminder):
    fire_dt = datetime.fromisoformat(reminder["fire_at"])
    job_id = f"reminder_{user_id}_{reminder['id']}"
    scheduler.add_job(
        fire_reminder,
        trigger=DateTrigger(run_date=fire_dt),
        args=[bot, user_id, reminder["id"]],
        id=job_id,
        replace_existing=True
    )

# ── /start ────────────────────────────────────────────────────────────────────
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    name = update.effective_user.first_name
    text = (
        f"👋 ¡Hola, *{name}*! Soy *RemindME* 🤖\n\n"
        "Tu asistente personal de recordatorios. Esto es lo que puedo hacer:\n\n"
        "⏰ *Recordatorios*\n"
        "  /remind — Crear recordatorio con fecha\n"
        "  /quick — Recordatorio rápido (texto libre)\n"
        "  /list — Ver todos tus recordatorios\n\n"
        "📝 *Notas rápidas*\n"
        "  /note — Guardar una nota\n"
        "  /notes — Ver tus notas\n\n"
        "📅 *Cuenta atrás*\n"
        "  /countdown — Crear cuenta atrás a un evento\n"
        "  /countdowns — Ver cuentas atrás activas\n\n"
        "⚙️ *Utilidades*\n"
        "  /timezone — Cambiar tu zona horaria\n"
        "  /stats — Tus estadísticas\n"
        "  /help — Ayuda\n"
    )
    await update.message.reply_text(text, parse_mode="Markdown")

# ── /help ─────────────────────────────────────────────────────────────────────
async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await cmd_start(update, ctx)

# ═══════════════════════════════════════════════════════════════════════════════
# REMIND FLOW
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_remind(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📝 ¿Qué quieres recordar?\n\n_Escribe el texto del recordatorio:_",
        parse_mode="Markdown"
    )
    return WAITING_REMINDER_TEXT

async def remind_got_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["remind_text"] = update.message.text
    await update.message.reply_text(
        "📅 ¿Para qué fecha?\n\n_Formato: DD/MM/YYYY (ej: 25/12/2025)_\nO escribe `hoy`, `mañana`",
        parse_mode="Markdown"
    )
    return WAITING_REMINDER_DATE

async def remind_got_date(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip().lower()
    data = load_data()
    user = get_user(data, update.effective_user.id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))
    today = datetime.now(tz).date()

    if text == "hoy":
        date = today
    elif text == "mañana":
        date = today + timedelta(days=1)
    else:
        try:
            date = datetime.strptime(text, "%d/%m/%Y").date()
        except ValueError:
            await update.message.reply_text("❌ Formato incorrecto. Usa DD/MM/YYYY o `hoy`/`mañana`.")
            return WAITING_REMINDER_DATE

    ctx.user_data["remind_date"] = date.isoformat()
    await update.message.reply_text(
        "🕐 ¿A qué hora?\n\n_Formato: HH:MM (ej: 09:30 o 21:00)_",
        parse_mode="Markdown"
    )
    return WAITING_REMINDER_TIME

async def remind_got_time(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        time_obj = datetime.strptime(text, "%H:%M").time()
    except ValueError:
        await update.message.reply_text("❌ Formato incorrecto. Usa HH:MM (ej: 09:30)")
        return WAITING_REMINDER_TIME

    ctx.user_data["remind_time"] = text

    keyboard = [
        [InlineKeyboardButton("🚫 Solo una vez", callback_data="repeat_none")],
        [InlineKeyboardButton("🔁 Cada día", callback_data="repeat_1d")],
        [InlineKeyboardButton("🔁 Cada 3 días", callback_data="repeat_3d")],
        [InlineKeyboardButton("🔁 Cada 5 días", callback_data="repeat_5d")],
        [InlineKeyboardButton("🔁 Cada semana", callback_data="repeat_7d")],
    ]
    await update.message.reply_text(
        "🔁 ¿Con qué frecuencia quieres que se repita?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return WAITING_REPEAT_CHOICE

async def remind_got_repeat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    choice = query.data.replace("repeat_", "")

    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))

    date_str = ctx.user_data["remind_date"]
    time_str = ctx.user_data["remind_time"]
    dt_naive = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    dt_aware = tz.localize(dt_naive)

    repeat = None if choice == "none" else choice

    reminder = {
        "id": next_id(user["reminders"]),
        "text": ctx.user_data["remind_text"],
        "fire_at": dt_aware.isoformat(),
        "next_fire": dt_aware.isoformat(),
        "repeat": repeat,
        "done": False,
        "created": datetime.now(tz).isoformat()
    }

    user["reminders"].append(reminder)
    save_data(data)

    schedule_reminder(ctx.bot, user_id, reminder)

    repeat_labels = {
        "none": "una vez",
        "1d": "cada día",
        "3d": "cada 3 días",
        "5d": "cada 5 días",
        "7d": "cada semana"
    }

    await query.edit_message_text(
        f"✅ *¡Recordatorio guardado!*\n\n"
        f"📝 {reminder['text']}\n"
        f"📅 {dt_aware.strftime('%d/%m/%Y a las %H:%M')}\n"
        f"🔁 Se repetirá {repeat_labels.get(choice, 'una vez')}",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

# ═══════════════════════════════════════════════════════════════════════════════
# QUICK REMIND
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_quick(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "⚡ *Recordatorio rápido*\n\n"
        "Escribe el texto. Puedes añadir tiempo al final:\n"
        "`Llamar al médico en 2h`\n"
        "`Comprar leche en 30min`\n"
        "`Reunión en 1d`",
        parse_mode="Markdown"
    )
    return WAITING_QUICK_TEXT

async def quick_got_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))
    now = datetime.now(tz)
    fire_dt = now

    # Parse "en Xh", "en Xmin", "en Xd"
    import re
    match = re.search(r'\ben\s+(\d+)(h|min|d)\b', text, re.IGNORECASE)
    if match:
        amount = int(match.group(1))
        unit = match.group(2).lower()
        if unit == "h":
            fire_dt = now + timedelta(hours=amount)
        elif unit == "min":
            fire_dt = now + timedelta(minutes=amount)
        elif unit == "d":
            fire_dt = now + timedelta(days=amount)
        clean_text = text[:match.start()].strip() + text[match.end():].strip()
    else:
        # Default: remind in 1 hour
        fire_dt = now + timedelta(hours=1)
        clean_text = text

    reminder = {
        "id": next_id(user["reminders"]),
        "text": clean_text or text,
        "fire_at": fire_dt.isoformat(),
        "next_fire": fire_dt.isoformat(),
        "repeat": None,
        "done": False,
        "created": now.isoformat()
    }

    user["reminders"].append(reminder)
    save_data(data)
    schedule_reminder(ctx.bot, user_id, reminder)

    await update.message.reply_text(
        f"⚡ *¡Recordatorio rápido guardado!*\n\n"
        f"📝 {reminder['text']}\n"
        f"🕐 Te avisaré el {fire_dt.strftime('%d/%m/%Y a las %H:%M')}",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

# ═══════════════════════════════════════════════════════════════════════════════
# LIST REMINDERS
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_list(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))

    active = [r for r in user["reminders"] if not r.get("done")]
    if not active:
        await update.message.reply_text("📭 No tienes recordatorios activos.\n\nUsa /remind o /quick para crear uno.")
        return

    text = "📋 *Tus recordatorios activos:*\n\n"
    keyboard = []
    for r in active:
        dt = datetime.fromisoformat(r["fire_at"])
        dt_local = dt.astimezone(tz)
        repeat_icon = "🔁" if r.get("repeat") else "1️⃣"
        text += f"{repeat_icon} *{r['text']}*\n   📅 {dt_local.strftime('%d/%m/%Y %H:%M')}\n\n"
        keyboard.append([InlineKeyboardButton(f"🗑 Borrar: {r['text'][:25]}", callback_data=f"del_{r['id']}")])

    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

async def cb_delete_reminder(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    reminder_id = int(query.data.split("_")[1])
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    user["reminders"] = [r for r in user["reminders"] if r["id"] != reminder_id]
    save_data(data)

    job_id = f"reminder_{user_id}_{reminder_id}"
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)

    await query.edit_message_text("🗑 Recordatorio eliminado.")

async def cb_done_reminder(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("✅ ¡Marcado como hecho!")
    reminder_id = int(query.data.split("_")[1])
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    for r in user["reminders"]:
        if r["id"] == reminder_id:
            r["done"] = True
            r["repeat"] = None
            break
    save_data(data)
    await query.edit_message_text(f"✅ Recordatorio completado. ¡Buen trabajo!")

# ═══════════════════════════════════════════════════════════════════════════════
# NOTES
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_note(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📝 *Nueva nota*\n\nEscribe el título de tu nota:",
        parse_mode="Markdown"
    )
    return WAITING_NOTE_TITLE

async def note_got_title(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["note_title"] = update.message.text.strip()
    await update.message.reply_text("✏️ Ahora escribe el contenido de la nota:")
    return WAITING_NOTE_TEXT

async def note_got_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))

    note = {
        "id": next_id(user["notes"]),
        "title": ctx.user_data["note_title"],
        "text": update.message.text.strip(),
        "created": datetime.now(tz).isoformat()
    }
    user["notes"].append(note)
    save_data(data)

    await update.message.reply_text(
        f"✅ *Nota guardada*\n\n📌 *{note['title']}*\n{note['text']}",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

async def cmd_notes(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)

    if not user["notes"]:
        await update.message.reply_text("📭 No tienes notas guardadas.\n\nUsa /note para crear una.")
        return

    text = "📓 *Tus notas:*\n\n"
    keyboard = []
    for n in user["notes"]:
        text += f"📌 *{n['title']}*\n{n['text'][:80]}{'...' if len(n['text']) > 80 else ''}\n\n"
        keyboard.append([InlineKeyboardButton(f"🗑 Borrar: {n['title'][:25]}", callback_data=f"delnote_{n['id']}")])

    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

async def cb_delete_note(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    note_id = int(query.data.split("_")[1])
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    user["notes"] = [n for n in user["notes"] if n["id"] != note_id]
    save_data(data)
    await query.edit_message_text("🗑 Nota eliminada.")

# ═══════════════════════════════════════════════════════════════════════════════
# COUNTDOWN
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_countdown(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📅 *Nueva cuenta atrás*\n\n¿Nombre del evento? (ej: Cumpleaños de Ana, Vacaciones...)",
        parse_mode="Markdown"
    )
    return WAITING_COUNTDOWN_NAME

async def countdown_got_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["countdown_name"] = update.message.text.strip()
    await update.message.reply_text(
        "📅 ¿Fecha del evento?\n\n_Formato: DD/MM/YYYY_",
        parse_mode="Markdown"
    )
    return WAITING_COUNTDOWN_DATE

async def countdown_got_date(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        target = datetime.strptime(text, "%d/%m/%Y")
    except ValueError:
        await update.message.reply_text("❌ Formato incorrecto. Usa DD/MM/YYYY")
        return WAITING_COUNTDOWN_DATE

    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))
    now = datetime.now(tz).replace(tzinfo=None)
    diff = target - now
    days_left = diff.days

    cd = {
        "id": next_id(user["countdowns"]),
        "name": ctx.user_data["countdown_name"],
        "target_date": target.isoformat(),
        "created": now.isoformat()
    }
    user["countdowns"].append(cd)
    save_data(data)

    emoji = "🎉" if days_left > 0 else "🔔"
    msg = (
        f"{emoji} *Cuenta atrás creada: {cd['name']}*\n\n"
        f"📅 Fecha: {target.strftime('%d/%m/%Y')}\n"
        f"⏳ Faltan *{days_left} días*"
    )
    if days_left < 0:
        msg = f"⚠️ *{cd['name']}* ya pasó hace {abs(days_left)} días."

    await update.message.reply_text(msg, parse_mode="Markdown")
    return ConversationHandler.END

async def cmd_countdowns(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    tz = pytz.timezone(user.get("timezone", DEFAULT_TZ))
    now = datetime.now(tz).replace(tzinfo=None)

    if not user["countdowns"]:
        await update.message.reply_text("📭 No tienes cuentas atrás.\n\nUsa /countdown para crear una.")
        return

    text = "📅 *Tus cuentas atrás:*\n\n"
    keyboard = []
    for cd in user["countdowns"]:
        target = datetime.fromisoformat(cd["target_date"])
        diff = (target - now).days
        if diff > 0:
            text += f"🎯 *{cd['name']}* → {target.strftime('%d/%m/%Y')} _(⏳ {diff} días)_\n\n"
        elif diff == 0:
            text += f"🎉 *{cd['name']}* → ¡*HOY*!\n\n"
        else:
            text += f"✅ *{cd['name']}* → {target.strftime('%d/%m/%Y')} _(pasó hace {abs(diff)} días)_\n\n"
        keyboard.append([InlineKeyboardButton(f"🗑 Borrar: {cd['name'][:25]}", callback_data=f"delcd_{cd['id']}")])

    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

async def cb_delete_countdown(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    cd_id = int(query.data.split("_")[1])
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    user["countdowns"] = [c for c in user["countdowns"] if c["id"] != cd_id]
    save_data(data)
    await query.edit_message_text("🗑 Cuenta atrás eliminada.")

# ═══════════════════════════════════════════════════════════════════════════════
# TIMEZONE
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_timezone(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🇪🇸 Madrid (Europe/Madrid)", callback_data="tz_Europe/Madrid")],
        [InlineKeyboardButton("🇬🇧 Londres (Europe/London)", callback_data="tz_Europe/London")],
        [InlineKeyboardButton("🇺🇸 Nueva York (America/New_York)", callback_data="tz_America/New_York")],
        [InlineKeyboardButton("🇺🇸 Los Ángeles (America/Los_Angeles)", callback_data="tz_America/Los_Angeles")],
        [InlineKeyboardButton("🇲🇽 Ciudad de México (America/Mexico_City)", callback_data="tz_America/Mexico_City")],
        [InlineKeyboardButton("🇦🇷 Buenos Aires (America/Argentina/Buenos_Aires)", callback_data="tz_America/Argentina/Buenos_Aires")],
    ]
    await update.message.reply_text(
        "🌍 *Elige tu zona horaria:*",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def cb_set_timezone(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tz_str = query.data.replace("tz_", "")
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)
    user["timezone"] = tz_str
    save_data(data)
    now = datetime.now(pytz.timezone(tz_str)).strftime("%H:%M")
    await query.edit_message_text(f"✅ Zona horaria actualizada a *{tz_str}*\n🕐 Hora actual: {now}", parse_mode="Markdown")

# ═══════════════════════════════════════════════════════════════════════════════
# STATS
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = load_data()
    user = get_user(data, user_id)

    total_reminders = len(user["reminders"])
    active_reminders = len([r for r in user["reminders"] if not r.get("done")])
    done_reminders = total_reminders - active_reminders
    recurring = len([r for r in user["reminders"] if r.get("repeat") and not r.get("done")])
    notes_count = len(user["notes"])
    countdowns_count = len(user["countdowns"])

    await update.message.reply_text(
        f"📊 *Tus estadísticas en RemindME*\n\n"
        f"⏰ Recordatorios activos: *{active_reminders}*\n"
        f"✅ Completados: *{done_reminders}*\n"
        f"🔁 Recurrentes: *{recurring}*\n"
        f"📝 Notas guardadas: *{notes_count}*\n"
        f"📅 Cuentas atrás: *{countdowns_count}*\n"
        f"🌍 Zona horaria: *{user.get('timezone', DEFAULT_TZ)}*",
        parse_mode="Markdown"
    )

# ═══════════════════════════════════════════════════════════════════════════════
# CANCEL
# ═══════════════════════════════════════════════════════════════════════════════
async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("❌ Operación cancelada.")
    return ConversationHandler.END

# ═══════════════════════════════════════════════════════════════════════════════
# RESTORE JOBS ON STARTUP
# ═══════════════════════════════════════════════════════════════════════════════
def restore_jobs(bot):
    data = load_data()
    now = datetime.now(pytz.utc)
    for user_id, user in data.items():
        for reminder in user.get("reminders", []):
            if reminder.get("done"):
                continue
            fire_dt = datetime.fromisoformat(reminder["fire_at"])
            if fire_dt.tzinfo is None:
                fire_dt = pytz.utc.localize(fire_dt)

            # If recurring and past, calculate next fire
            repeat = reminder.get("repeat")
            if repeat and fire_dt < now:
                intervals = {"1d": 1, "3d": 3, "5d": 5, "7d": 7}
                days = intervals.get(repeat, 1)
                while fire_dt < now:
                    fire_dt += timedelta(days=days)
                reminder["next_fire"] = fire_dt.isoformat()
                reminder["fire_at"] = fire_dt.isoformat()

            if fire_dt > now:
                schedule_reminder(bot, int(user_id), reminder)

    save_data(data)

# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════
def main():
    app = Application.builder().token(TOKEN).build()

    # Remind flow
    remind_conv = ConversationHandler(
        entry_points=[CommandHandler("remind", cmd_remind)],
        states={
            WAITING_REMINDER_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, remind_got_text)],
            WAITING_REMINDER_DATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, remind_got_date)],
            WAITING_REMINDER_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, remind_got_time)],
            WAITING_REPEAT_CHOICE: [CallbackQueryHandler(remind_got_repeat, pattern=r"^repeat_")],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    # Quick flow
    quick_conv = ConversationHandler(
        entry_points=[CommandHandler("quick", cmd_quick)],
        states={
            WAITING_QUICK_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, quick_got_text)],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    # Note flow
    note_conv = ConversationHandler(
        entry_points=[CommandHandler("note", cmd_note)],
        states={
            WAITING_NOTE_TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, note_got_title)],
            WAITING_NOTE_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, note_got_text)],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    # Countdown flow
    countdown_conv = ConversationHandler(
        entry_points=[CommandHandler("countdown", cmd_countdown)],
        states={
            WAITING_COUNTDOWN_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, countdown_got_name)],
            WAITING_COUNTDOWN_DATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, countdown_got_date)],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(remind_conv)
    app.add_handler(quick_conv)
    app.add_handler(note_conv)
    app.add_handler(countdown_conv)
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("notes", cmd_notes))
    app.add_handler(CommandHandler("countdowns", cmd_countdowns))
    app.add_handler(CommandHandler("timezone", cmd_timezone))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CallbackQueryHandler(cb_delete_reminder, pattern=r"^del_\d+$"))
    app.add_handler(CallbackQueryHandler(cb_done_reminder, pattern=r"^done_\d+$"))
    app.add_handler(CallbackQueryHandler(cb_delete_note, pattern=r"^delnote_\d+$"))
    app.add_handler(CallbackQueryHandler(cb_delete_countdown, pattern=r"^delcd_\d+$"))
    app.add_handler(CallbackQueryHandler(cb_set_timezone, pattern=r"^tz_"))

    scheduler.start()
    restore_jobs(app.bot)

    logger.info("🤖 RemindME bot arrancado!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
