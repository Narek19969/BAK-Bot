# bot.py — manueller Zustandsautomat, der den gesamten Dialogfluss korrekt steuert.

import re
from datetime import datetime
from typing import Set, List

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters
)

# Konfiguration (Token und Admin-Chat-ID eingebettet)
BOT_TOKEN = "8462971057:AAFjZNsucikp9cTCr4-rFsGDclOP-EZJXkM"
ADMIN_CHAT_ID = 5551098722
PRIVACY_URL = (
    "https://www.bildungsakademie-kiel.de/index.php/de/component/"
    "sppagebuilder/page/159"
)

# Optionen
EMPLOYMENT_OPTIONS = [
    "Полная занятость",
    "Частичная занятость",
    "Minijob",
    "Ausbildung",
]

BARRIERS_LIST = [
    "🏠 Жилищная ситуация",
    "🚗 Мобильность",
    "🚫 Нет водительских прав",
    "🚌 Нет билета на общественный транспорт",
    "👨‍👩‍👧 Обязанности по уходу (дети / родственники)",
    "📄 Проблемы с документами",
]

# Validierungsfunktionen
def is_valid_date(value: str) -> bool:
    try:
        datetime.strptime(value, "%d.%m.%Y")
        return True
    except ValueError:
        return False

def is_valid_phone(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    return len(digits) >= 7

# Tastaturen
def build_continue_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Продолжить", callback_data="CONTINUE")]]
    )

def build_employment_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(EMPLOYMENT_OPTIONS[0], callback_data="EMP_0"),
            InlineKeyboardButton(EMPLOYMENT_OPTIONS[1], callback_data="EMP_1"),
        ],
        [
            InlineKeyboardButton(EMPLOYMENT_OPTIONS[2], callback_data="EMP_2"),
            InlineKeyboardButton(EMPLOYMENT_OPTIONS[3], callback_data="EMP_3"),
        ],
        [InlineKeyboardButton("🏠 В начало", callback_data="HOME")],
    ])

def build_profession_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Указать свой вариант", callback_data="PROF_FREE")],
        [InlineKeyboardButton("❓ Нужна консультация", callback_data="PROF_CONSULT")],
        [
            InlineKeyboardButton("↩️ Назад", callback_data="BACK"),
            InlineKeyboardButton("🏠 В начало", callback_data="HOME"),
        ],
    ])

def build_barriers_keyboard(selected: Set[int]) -> InlineKeyboardMarkup:
    rows = []
    for idx, text in enumerate(BARRIERS_LIST):
        label = f"✅ {text}" if idx in selected else text
        rows.append([InlineKeyboardButton(label, callback_data=f"BAR_{idx}")])
    rows.append([InlineKeyboardButton("✍️ Другое (свой вариант)", callback_data="BAR_OTHER")])
    rows.append([InlineKeyboardButton("Готово ➜ дальше", callback_data="BAR_DONE")])
    rows.append([
        InlineKeyboardButton("↩️ Назад", callback_data="BACK"),
        InlineKeyboardButton("🏠 В начало", callback_data="HOME"),
    ])
    return InlineKeyboardMarkup(rows)

def build_privacy_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Отправить", callback_data="SEND")]])

# Bericht für Admin
def create_admin_report(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> str:
    employment = context.user_data.get("employment", "-")
    profession = context.user_data.get("profession", "-")
    barriers = context.user_data.get("barriers", set())
    barrier_texts: List[str] = [BARRIERS_LIST[i] for i in sorted(barriers)]
    barrier_other: List[str] = context.user_data.get("barrier_other", [])
    contact = context.user_data.get("contact", {})

    if barrier_other:
        barrier_texts.append("Другое: " + "; ".join(barrier_other))

    lines = [
        "НОВОЕ ОБРАЩЕНИЕ (бот)",
        "",
        f"Формат занятости: {employment}",
        f"Желаемая профессия: {profession}",
        "",
        "Препятствия:",
    ]
    if barrier_texts:
        for b in barrier_texts:
            lines.append(f" - {b}")
    else:
        lines.append(" - (не указаны)")
    lines += [
        "",
        "Контактные данные:",
        f"ФИО: {contact.get('name', '-')}",
        f"Дата рождения: {contact.get('dob', '-')}",
        f"Телефон: {contact.get('phone', '-')}",
        f"Удобное время звонка: {contact.get('time', '-')}",
        f"E-mail (опц.): {contact.get('email', '-')}",
        "",
        "Источник: Bildungsakademie Kiel — Академия образования Киль",
        f"Время (Europe/Berlin): {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        f"User ID: {user_id}",
    ]
    return "\n".join(lines)

# Handler für /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    reset_user_data(context)
    context.user_data["state"] = "welcome"
    text = (
        "Добро пожаловать в **Bildungsakademie Kiel — Академия образования Киль**.\n\n"
        "Мы помогаем вам найти работу и устранить препятствия на пути к трудоустройству.\n"
        "Для вас это **полностью бесплатно** в рамках действующих программ поддержки занятости.\n\n"
        "Пожалуйста, ответьте на несколько вопросов — наш специалист свяжется с вами."
    )
    await update.message.reply_text(
        text, parse_mode="Markdown", reply_markup=build_continue_keyboard()
    )

# Callback-Handler
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data
    state = context.user_data.get("state")

    # HOME reset: zurück zur Begrüßung
    if data == "HOME":
        await go_home(query, context)
        return

    # BACK: einen Schritt zurück
    if data == "BACK":
        if state == "profession":
            context.user_data["state"] = "choose_employment"
            await query.edit_message_text(
                "Пожалуйста, укажите интересующий формат занятости.",
                reply_markup=build_employment_keyboard(),
            )
            return
        elif state in ("barriers", "barrier_other"):
            context.user_data["state"] = "profession"
            await query.edit_message_text(
                "Укажите желаемое направление или профессию. Если затрудняетесь — выберите консультацию.",
                reply_markup=build_profession_keyboard(),
            )
            return
        return

    # Ablauf basierend auf aktuellem Zustand
    if state == "welcome":
        if data == "CONTINUE":
            context.user_data["state"] = "choose_employment"
            await query.edit_message_text(
                "Пожалуйста, укажите интересующий формат занятости.",
                reply_markup=build_employment_keyboard(),
            )
        return

    if state == "choose_employment" and data.startswith("EMP_"):
        idx = int(data.split("_", 1)[1])
        context.user_data["employment"] = EMPLOYMENT_OPTIONS[idx]
        context.user_data["state"] = "profession"
        await query.edit_message_text(
            "Укажите желаемое направление или профессию. Если затрудняетесь — выберите консультацию.",
            reply_markup=build_profession_keyboard(),
        )
        return

    if state == "profession":
        if data == "PROF_FREE":
            context.user_data["state"] = "profession_free"
            await query.edit_message_text(
                "Пожалуйста, напишите текстом вашу желаемую профессию/направление."
            )
        elif data == "PROF_CONSULT":
            context.user_data["profession"] = "нужна консультация"
            context.user_data["state"] = "barriers"
            selected = context.user_data.get("barriers", set())
            await query.edit_message_text(
                "Отметьте, что мешает вам выйти на работу. Можно выбрать несколько вариантов.",
                reply_markup=build_barriers_keyboard(selected),
            )
        return

    if state == "barriers" and data.startswith("BAR_"):
        tag = data.split("_", 1)[1]
        if tag == "OTHER":
            context.user_data["state"] = "barrier_other"
            await query.edit_message_text("Пожалуйста, опишите препятствие текстом.")
        elif tag == "DONE":
            context.user_data["state"] = "contact_name"
            await query.edit_message_text(
                "Укажите, пожалуйста, ваши контактные данные.\n\n1) Фамилия, Имя"
            )
        else:
            index = int(tag)
            selected: Set[int] = context.user_data.setdefault("barriers", set())
            if index in selected:
                selected.remove(index)
            else:
                selected.add(index)
            await query.edit_message_reply_markup(
                reply_markup=build_barriers_keyboard(selected)
            )
        return

    if state == "privacy_info" and data == "SEND":
        report = create_admin_report(context, update.effective_user.id)
        try:
            if ADMIN_CHAT_ID:
                await context.bot.send_message(chat_id=ADMIN_CHAT_ID, text=report)
        except Exception:
            pass
        await query.edit_message_text(
            "Спасибо! Ваши сведения отправлены. "
            "Специалист **Bildungsakademie Kiel — Академия образования Киль** свяжется с вами в ближайшее время.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🔁 В начало", callback_data="HOME")]]
            ),
        )
        context.user_data["state"] = "done"
        return

# Nachricht-Handler für Freitexte
async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    state = context.user_data.get("state")
    if state is None:
        return
    text = update.message.text.strip()

    if state == "profession_free":
        context.user_data["profession"] = text[:200]
        context.user_data["state"] = "barriers"
        selected = context.user_data.get("barriers", set())
        await update.message.reply_text(
            "Отметьте, что мешает вам выйти на работу. Можно выбрать несколько вариантов.",
            reply_markup=build_barriers_keyboard(selected),
        )
        return

    if state == "barrier_other":
        if text:
            context.user_data.setdefault("barrier_other", []).append(text[:200])
        context.user_data["state"] = "barriers"
        selected = context.user_data.get("barriers", set())
        await update.message.reply_text(
            "Добавлено. Отметьте, что ещё мешает — или нажмите «Готово ➜ дальше».",
            reply_markup=build_barriers_keyboard(selected),
        )
        return

    if state == "contact_name":
        context.user_data.setdefault("contact", {})["name"] = text[:120]
        context.user_data["state"] = "contact_dob"
        await update.message.reply_text(
            "2) Дата рождения (формат ДД.ММ.ГГГГ). Пример: 07.03.1990"
        )
        return

    if state == "contact_dob":
        if not is_valid_date(text):
            await update.message.reply_text(
                "Пожалуйста, введите дату в формате ДД.ММ.ГГГГ (например 07.03.1990)."
            )
            return
        context.user_data.setdefault("contact", {})["dob"] = text
        context.user_data["state"] = "contact_phone"
        await update.message.reply_text("3) Телефон (можно с кодом страны, напр. +49 …)")
        return

    if state == "contact_phone":
        if not is_valid_phone(text):
            await update.message.reply_text(
                "Пожалуйста, укажите действительный номер телефона (минимум 7 цифр)."
            )
            return
        context.user_data.setdefault("contact", {})["phone"] = text
        context.user_data["state"] = "contact_time"
        await update.message.reply_text(
            "4) Когда вам удобнее принять звонок? (дни/часы)"
        )
        return

    if state == "contact_time":
        context.user_data.setdefault("contact", {})["time"] = text[:120]
        context.user_data["state"] = "contact_email"
        await update.message.reply_text(
            "5) E-mail (необязательно). Если не хотите указывать — напишите «нет»."
        )
        return

    if state == "contact_email":
        if text.lower() in ("нет", "nein", "none", "no", "-", "—"):
            email = None
        else:
            email = text
        context.user_data.setdefault("contact", {})["email"] = email
        context.user_data["state"] = "privacy_info"
        privacy_text = (
            "📘 **Информация о защите данных**\n"
            "Ваши данные используются **исключительно** для обработки вашего запроса"
            "по вопросам трудоустройства и профориентации.\n\n"
            f"Полная Политика конфиденциальности: {PRIVACY_URL}"
        )
        await update.message.reply_text(
            privacy_text, parse_mode="Markdown", reply_markup=build_privacy_keyboard()
        )
        return

# Home-Funktion zum Zurücksetzen
async def go_home(query: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    reset_user_data(context)
    context.user_data["state"] = "welcome"
    await query.edit_message_text(
        (
            "Добро пожаловать в **Bildungsakademie Kiel — Академия образования Киль**.\n\n"
            "Мы помогаем вам найти работу и устранить препятствия на пути к трудоустройству.\n"
            "Для вас это **полностью бесплатно** в рамках действующих программ поддержки занятости.\n\n"
            "Пожалуйста, ответьте на несколько вопросов — наш специалист свяжется с вами."
        ),
        parse_mode="Markdown",
        reply_markup=build_continue_keyboard(),
    )

# Reset-Funktion
def reset_user_data(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    context.user_data.update({
        "state": None,
        "employment": None,
        "profession": None,
        "barriers": set(),
        "barrier_other": [],
        "contact": {},
    })

# Hauptfunktion
def main() -> None:
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(callback_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    application.run_polling()

if __name__ == "__main__":
    main()
