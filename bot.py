import pip_system_certs.bootstrap  # noqa: F401

import logging
import os
from datetime import date, datetime, timedelta

from dotenv import load_dotenv
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
)

from config import (
    MAX_BOOKING_DAYS_AHEAD,
    SERVICE_BY_ID,
    SERVICES,
    SLOT_MINUTES,
    WORKING_HOURS_END,
    WORKING_HOURS_START,
)
from database import create_booking, get_user_bookings, init_db, is_slot_taken

load_dotenv()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

CHOOSING_SERVICE, CHOOSING_DATE, CHOOSING_TIME, CONFIRMING = range(4)

WEEKDAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MONTHS_RU = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]


def format_date_ru(value: date) -> str:
    weekday = WEEKDAYS_RU[value.weekday()]
    return f"{weekday}, {value.day} {MONTHS_RU[value.month - 1]}"


def build_service_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                f"{service.name} — {service.price} ₽",
                callback_data=f"service:{service.id}",
            )
        ]
        for service in SERVICES
    ]
    rows.append([InlineKeyboardButton("Отмена", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


def build_date_keyboard() -> InlineKeyboardMarkup:
    today = date.today()
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []

    for offset in range(1, MAX_BOOKING_DAYS_AHEAD + 1):
        day = today + timedelta(days=offset)
        if day.weekday() == 6:
            continue

        label = format_date_ru(day)
        row.append(InlineKeyboardButton(label, callback_data=f"date:{day.isoformat()}"))
        if len(row) == 2:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    rows.append([InlineKeyboardButton("Назад", callback_data="back:service")])
    rows.append([InlineKeyboardButton("Отмена", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


def generate_time_slots() -> list[str]:
    slots: list[str] = []
    current = datetime.combine(date.today(), WORKING_HOURS_START)
    end = datetime.combine(date.today(), WORKING_HOURS_END)

    while current < end:
        slots.append(current.strftime("%H:%M"))
        current += timedelta(minutes=SLOT_MINUTES)

    return slots


def build_time_keyboard(booking_date: date) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []

    for slot in generate_time_slots():
        if is_slot_taken(booking_date, slot):
            continue

        row.append(InlineKeyboardButton(slot, callback_data=f"time:{slot}"))
        if len(row) == 4:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    if not rows:
        rows.append(
            [InlineKeyboardButton("Нет свободных слотов", callback_data="noop")]
        )

    rows.append([InlineKeyboardButton("Назад", callback_data="back:date")])
    rows.append([InlineKeyboardButton("Отмена", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


def build_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Подтвердить", callback_data="confirm:yes")],
            [InlineKeyboardButton("Назад", callback_data="back:time")],
            [InlineKeyboardButton("Отмена", callback_data="cancel")],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    text = (
        "Добро пожаловать в барбершоп!\n\n"
        "Здесь вы можете записаться на услугу: выберите услугу, дату и время.\n\n"
        "Команды:\n"
        "/zapis — новая запись\n"
        "/zapisi — мои записи\n"
        "/otmena — отменить текущую запись"
    )
    await update.message.reply_text(text)
    return ConversationHandler.END


async def book(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text(
        "Выберите услугу:",
        reply_markup=build_service_keyboard(),
    )
    return CHOOSING_SERVICE


async def my_bookings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    bookings = get_user_bookings(update.effective_user.id)
    if not bookings:
        await update.message.reply_text("У вас пока нет записей.")
        return

    lines = ["Ваши записи:\n"]
    for item in bookings:
        booking_date = date.fromisoformat(item["booking_date"])
        lines.append(
            f"• {item['service_name']} — {item['price']} ₽\n"
            f"  {format_date_ru(booking_date)}, {item['booking_time']}"
        )

    await update.message.reply_text("\n".join(lines))


async def choose_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("Запись отменена.")
        return ConversationHandler.END

    service_id = query.data.removeprefix("service:")
    service = SERVICE_BY_ID.get(service_id)
    if not service:
        await query.edit_message_text("Услуга не найдена. Начните снова: /zapis")
        return ConversationHandler.END

    context.user_data["service_id"] = service.id
    context.user_data["service_name"] = service.name
    context.user_data["price"] = service.price

    await query.edit_message_text(
        f"Услуга: {service.name}\n\nВыберите дату:",
        reply_markup=build_date_keyboard(),
    )
    return CHOOSING_DATE


async def choose_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("Запись отменена.")
        return ConversationHandler.END

    if query.data == "back:service":
        await query.edit_message_text(
            "Выберите услугу:",
            reply_markup=build_service_keyboard(),
        )
        return CHOOSING_SERVICE

    booking_date = date.fromisoformat(query.data.removeprefix("date:"))
    context.user_data["booking_date"] = booking_date.isoformat()

    await query.edit_message_text(
        f"Дата: {format_date_ru(booking_date)}\n\nВыберите время:",
        reply_markup=build_time_keyboard(booking_date),
    )
    return CHOOSING_TIME


async def choose_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("Запись отменена.")
        return ConversationHandler.END

    if query.data == "back:date":
        await query.edit_message_text(
            f"Услуга: {context.user_data['service_name']}\n\nВыберите дату:",
            reply_markup=build_date_keyboard(),
        )
        return CHOOSING_DATE

    if query.data == "noop":
        return CHOOSING_TIME

    booking_time = query.data.removeprefix("time:")
    context.user_data["booking_time"] = booking_time
    booking_date = date.fromisoformat(context.user_data["booking_date"])

    summary = (
        "Проверьте запись:\n\n"
        f"Услуга: {context.user_data['service_name']}\n"
        f"Стоимость: {context.user_data['price']} ₽\n"
        f"Дата: {format_date_ru(booking_date)}\n"
        f"Время: {booking_time}"
    )

    await query.edit_message_text(summary, reply_markup=build_confirm_keyboard())
    return CONFIRMING


async def confirm_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("Запись отменена.")
        return ConversationHandler.END

    if query.data == "back:time":
        booking_date = date.fromisoformat(context.user_data["booking_date"])
        await query.edit_message_text(
            f"Дата: {format_date_ru(booking_date)}\n\nВыберите время:",
            reply_markup=build_time_keyboard(booking_date),
        )
        return CHOOSING_TIME

    user = update.effective_user
    booking_date = date.fromisoformat(context.user_data["booking_date"])
    booking_time = context.user_data["booking_time"]

    booking_id = create_booking(
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        service_id=context.user_data["service_id"],
        service_name=context.user_data["service_name"],
        price=context.user_data["price"],
        booking_date=booking_date,
        booking_time=booking_time,
    )

    if booking_id is None:
        await query.edit_message_text(
            "Это время уже занято. Выберите другое время: /zapis",
        )
        return ConversationHandler.END

    message = (
        "Запись подтверждена!\n\n"
        f"Услуга: {context.user_data['service_name']}\n"
        f"Дата: {format_date_ru(booking_date)}\n"
        f"Время: {booking_time}\n"
        f"Номер записи: #{booking_id}\n\n"
        "Ждём вас в барбершопе!"
    )
    await query.edit_message_text(message)

    admin_chat_id = os.getenv("ADMIN_CHAT_ID")
    if admin_chat_id:
        try:
            await context.bot.send_message(
                chat_id=int(admin_chat_id),
                text=(
                    "Новая запись:\n\n"
                    f"Клиент: {user.full_name}"
                    + (f" (@{user.username})" if user.username else "")
                    + f"\nУслуга: {context.user_data['service_name']}\n"
                    f"Дата: {format_date_ru(booking_date)}\n"
                    f"Время: {booking_time}\n"
                    f"Запись #{booking_id}"
                ),
            )
        except (TypeError, ValueError):
            logger.warning("Некорректный ADMIN_CHAT_ID")

    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    if update.message:
        await update.message.reply_text("Запись отменена.")
    return ConversationHandler.END


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands(
        [
            BotCommand("start", "Начать работу с ботом"),
            BotCommand("zapis", "Записаться на услугу"),
            BotCommand("zapisi", "Мои записи"),
            BotCommand("otmena", "Отменить текущую запись"),
        ]
    )


def main() -> None:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Укажите BOT_TOKEN в файле .env")
    if token == "your_telegram_bot_token_here":
        raise RuntimeError(
            "В файле .env стоит пример токена.\n"
            "Откройте @BotFather в Telegram, получите API Token и вставьте его в .env:\n"
            "BOT_TOKEN=ваш_настоящий_токен"
        )

    init_db()

    application = (
        Application.builder()
        .token(token)
        .post_init(post_init)
        .build()
    )

    booking_handler = ConversationHandler(
        entry_points=[
            CommandHandler("zapis", book),
            CommandHandler("book", book),
        ],
        states={
            CHOOSING_SERVICE: [CallbackQueryHandler(choose_service)],
            CHOOSING_DATE: [CallbackQueryHandler(choose_date)],
            CHOOSING_TIME: [CallbackQueryHandler(choose_time)],
            CONFIRMING: [CallbackQueryHandler(confirm_booking)],
        },
        fallbacks=[
            CommandHandler("otmena", cancel),
            CommandHandler("cancel", cancel),
        ],
        allow_reentry=True,
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("zapisi", my_bookings))
    application.add_handler(CommandHandler("mybookings", my_bookings))
    application.add_handler(booking_handler)

    logger.info("Бот запущен")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
