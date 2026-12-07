import os
import psycopg
from psycopg_pool import ConnectionPool
import uuid
import json
import re
import logging
from datetime import datetime, timezone, timedelta

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

CASHBACK_10000 = int(os.getenv("CASHBACK_10000", "10000"))
CASHBACK_7000 = int(os.getenv("CASHBACK_7000", "7000"))
CASHBACK_5000 = int(os.getenv("CASHBACK_5000", "5000"))
CASHBACK_3000 = int(os.getenv("CASHBACK_3000", "3000"))

PRODUCTS = {
    "pods_pro_2": {"uz": "🎧 Pods Pro 2 — 169 000 so'm", "ru": "🎧 Pods Pro 2 — 169 000 сум", "options": {"photo_text": 10000, "text_only": 7000, "stars_only": 5000}},
    "pods_pro_2_99": {"uz": "🎧 Pods Pro 2 — 99 000 so'm", "ru": "🎧 Pods Pro 2 — 99 000 сум", "options": {"photo_text": 5000, "text_only": 3000}},
    "pods_pro_3": {"uz": "🎧 Pods Pro 3", "ru": "🎧 Pods Pro 3", "options": {"photo_text": 10000, "text_only": 7000, "stars_only": 5000}},
    "smart_watch": {"uz": "⌚ Smart Watch", "ru": "⌚ Smart Watch", "options": {"photo_text": 10000, "text_only": 7000, "stars_only": 5000}},
    "charger_20w_2pin": {"uz": "🔌 20W 2-pin zaryadlovchi", "ru": "🔌 Зарядное устройство 20W, 2-pin", "options": {"photo_text": 5000, "text_only": 3000}},
    "charger_20w_3pin": {"uz": "🔌 20W 3-pin zaryadlovchi", "ru": "🔌 Зарядное устройство 20W, 3-pin", "options": {"photo_text": 5000, "text_only": 3000}},
    "charger_25w": {"uz": "🔌 25W zaryadlovchi", "ru": "🔌 Зарядное устройство 25W", "options": {"photo_text": 5000, "text_only": 3000}},
    "samsung_charger": {"uz": "🔌 Samsung zaryadlovchi", "ru": "🔌 Зарядное устройство Samsung", "options": {"text_only": 3000}},
    "charger_20w_3pin_set": {"uz": "🔌 20W 3-pin to'plam: galovka + kabel", "ru": "🔌 Комплект 20W 3-pin: блок + кабель", "options": {"photo_text": 10000, "text_only": 7000, "stars_only": 5000}},
    "charger_35w_typec": {"uz": "🔌 35W Type-C → Type-C zaryadlovchi", "ru": "🔌 Зарядное устройство 35W Type-C → Type-C", "options": {"photo_text": 5000, "text_only": 3000}},
    "microphone": {"uz": "🎤 Mikrofon", "ru": "🎤 Микрофон", "options": {"photo_text": 10000, "text_only": 7000, "stars_only": 5000}},
    "smart_bracelet": {"uz": "⌚ Smart Braslet", "ru": "⌚ Смарт-браслет", "options": {"photo_text": 10000, "text_only": 7000, "stars_only": 5000}},
}

REVIEW_LABELS = {
    "photo_text": {"uz": "5⭐ + matnli sharh + rasm", "ru": "5⭐ + текстовый отзыв + фото"},
    "text_only": {"uz": "5⭐ + matnli sharh, rasmsiz", "ru": "5⭐ + текстовый отзыв без фото"},
    "stars_only": {"uz": "faqat 5⭐", "ru": "только 5⭐"},
}

# Bir kunda bir xaridor necha marta cashback so'rashi mumkin
CASHBACK_DAILY_LIMIT = int(os.getenv("CASHBACK_DAILY_LIMIT", "3"))

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi.")

GUIDE_PHOTO_1 = "AgACAgIAAxkBAAIDMWo4_9ZToYgCec7qEF_Z-plLM0utAAKDGGsbR4DISfKxBgpz39MsAQADAgADeQADPAQ"
GUIDE_PHOTO_2 = "AgACAgIAAxkBAAIDM2o4_-KOnd6p4SsOp7OIIscJmwZpAAKEGGsbR4DISfITu_KkA6kFAQADAgADeQADPAQ"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL topilmadi. Railway Variables bo‘limiga PostgreSQL ulanishini kiriting.")
# Railway PostgreSQL URI: postgres://... and postgresql://... are supported.
_db_pool = ConnectionPool(conninfo=DATABASE_URL, min_size=1, max_size=6, open=False)

class PgCursor:
    """Existing SQLite-style '?' bound params mapped to psycopg '%s' safely."""
    def __init__(self, cursor):
        self._cursor = cursor
    def execute(self, sql, params=None):
        self._cursor.execute(sql.replace('?', '%s'), params)
        return self
    def fetchone(self):
        return self._cursor.fetchone()
    def fetchall(self):
        return self._cursor.fetchall()
    @property
    def description(self):
        return self._cursor.description

class PgDb:
    def __init__(self):
        self._conn = _db_pool.getconn()
        self._closed = False
    def cursor(self):
        return PgCursor(self._conn.cursor())
    def execute(self, sql, params=None):
        return self.cursor().execute(sql, params)
    def commit(self):
        self._conn.commit()
    def rollback(self):
        self._conn.rollback()
    def close(self):
        if not self._closed:
            try:
                self._conn.rollback()   # close unfinished read transactions safely
            finally:
                _db_pool.putconn(self._conn)
                self._closed = True
UZ_TZ = timezone(timedelta(hours=5))

# Faqat chek so'rash uchun pending (kichik, xotirada saqlash mumkin)
pending_check_requests = {}  # complaint_id -> telegram_id
pending_admin_replies = {}   # complaint_id -> {text, lang}


# =========================
# DATABASE
# =========================

def now_text():
    return datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S")


def today_text():
    return datetime.now(UZ_TZ).strftime("%Y-%m-%d")


def db():
    return PgDb()


def init_db():
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id BIGINT PRIMARY KEY,
            full_name TEXT,
            username TEXT,
            language TEXT DEFAULT 'uz',
            created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS cashback_requests (
            request_id TEXT PRIMARY KEY,
            telegram_id BIGINT,
            username TEXT,
            full_name TEXT,
            language TEXT,
            card_number TEXT,
            card_owner TEXT,
            status TEXT,
            amount INTEGER DEFAULT 0,
            created_at TEXT,
            updated_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS complaints (
            complaint_id TEXT PRIMARY KEY,
            telegram_id BIGINT,
            username TEXT,
            full_name TEXT,
            language TEXT,
            complaint_type TEXT,
            negative_review TEXT,
            has_negative_screenshot TEXT,
            complaint_text TEXT,
            has_problem_image TEXT,
            status TEXT,
            admin_reply TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)

    # Cashback tizimining yangi ustunlari. Eski baza ham saqlanib qoladi.
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='cashback_requests'")
    existing_columns = {row[0] for row in cur.fetchall()}
    new_columns = {
        "product_key": "TEXT",
        "product_name": "TEXT",
        "review_type": "TEXT",
        "requested_amount": "INTEGER DEFAULT 0",
        "screenshot_file_id": "TEXT",
        "screenshot_unique_id": "TEXT",
        "admin_chat_id": "BIGINT",
        "admin_message_id": "INTEGER",
        "close_reason": "TEXT",
        "check_requested": "INTEGER DEFAULT 0",
    }
    for column, column_type in new_columns.items():
        if column not in existing_columns:
            cur.execute(f"ALTER TABLE cashback_requests ADD COLUMN {column} {column_type}")

    conn.commit()
    conn.close()


def add_user(user, lang="uz"):
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT telegram_id FROM users WHERE telegram_id = ?", (user.id,))
    exists = cur.fetchone()
    if exists:
        cur.execute(
            "UPDATE users SET full_name = ?, username = ? WHERE telegram_id = ?",
            (user.full_name or "", user.username or "", user.id)
        )
    else:
        cur.execute(
            "INSERT INTO users (telegram_id, full_name, username, language, created_at) VALUES (?, ?, ?, ?, ?)",
            (user.id, user.full_name or "", user.username or "", lang, now_text())
        )
    conn.commit()
    conn.close()


def set_user_language(telegram_id, lang):
    conn = db()
    cur = conn.cursor()
    cur.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (lang, telegram_id))
    conn.commit()
    conn.close()


def get_user_language(telegram_id):
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT language FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cur.fetchone()
    conn.close()
    if row and row[0] in ["uz", "ru"]:
        return row[0]
    return "uz"


def save_cashback_request(request_id, message, lang, card_number, card_owner):
    conn = db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO cashback_requests (
            request_id, telegram_id, username, full_name, language,
            card_number, card_owner, status, amount, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            request_id,
            message.from_user.id,
            message.from_user.username or "",
            message.from_user.full_name or "",
            lang,
            card_number,
            card_owner,
            "pending",
            0,
            now_text(),
            now_text()
        )
    )
    conn.commit()
    conn.close()


def update_cashback_status(request_id, status, amount=None):
    conn = db()
    cur = conn.cursor()
    if amount is not None:
        cur.execute(
            "UPDATE cashback_requests SET status = ?, amount = ?, updated_at = ? WHERE request_id = ?",
            (status, amount, now_text(), request_id)
        )
    else:
        cur.execute(
            "UPDATE cashback_requests SET status = ?, updated_at = ? WHERE request_id = ?",
            (status, now_text(), request_id)
        )
    conn.commit()
    conn.close()


def get_cashback_request(request_id):
    """DB dan cashback arizasini olish — pending dict o'rniga"""
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM cashback_requests WHERE request_id = ?", (request_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    cols = ["request_id", "telegram_id", "username", "full_name", "language",
            "card_number", "card_owner", "status", "amount", "created_at", "updated_at"]
    return dict(zip(cols, row))


def get_daily_cashback_count(telegram_id):
    """Bugun ushbu foydalanuvchi nechta cashback so'ragan"""
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) FROM cashback_requests WHERE telegram_id = ? AND LEFT(created_at, 10) = ?",
        (telegram_id, today_text())
    )
    count = cur.fetchone()[0]
    conn.close()
    return count


def save_complaint(complaint_id, message, lang, data):
    conn = db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO complaints (
            complaint_id, telegram_id, username, full_name, language,
            complaint_type, negative_review, has_negative_screenshot,
            complaint_text, has_problem_image, status, admin_reply,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            complaint_id,
            message.from_user.id,
            message.from_user.username or "",
            message.from_user.full_name or "",
            lang,
            data.get("complaint_type", ""),
            data.get("negative_review", ""),
            data.get("has_negative_screenshot", "yoq"),
            data.get("complaint_text", ""),
            data.get("has_problem_image", "yoq"),
            "pending",
            "",
            now_text(),
            now_text()
        )
    )
    conn.commit()
    conn.close()


def update_complaint_status(complaint_id, status, admin_reply=""):
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE complaints SET status = ?, admin_reply = ?, updated_at = ? WHERE complaint_id = ?",
        (status, admin_reply, now_text(), complaint_id)
    )
    conn.commit()
    conn.close()


def get_complaint(complaint_id):
    """DB dan shikoyatni olish — pending dict o'rniga"""
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM complaints WHERE complaint_id = ?", (complaint_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    cols = ["complaint_id", "telegram_id", "username", "full_name", "language",
            "complaint_type", "negative_review", "has_negative_screenshot",
            "complaint_text", "has_problem_image", "status", "admin_reply",
            "created_at", "updated_at"]
    return dict(zip(cols, row))


# =========================
# HISOBOT (STATISTIKA)
# =========================

def get_report_stats():
    conn = db()
    cur = conn.cursor()
    today = today_text()

    # Hafta boshlangani (dushanba)
    now = datetime.now(UZ_TZ)
    week_start = (now - timedelta(days=now.weekday())).strftime("%Y-%m-%d")

    # Oy boshlangani
    month_start = now.strftime("%Y-%m-01")

    def cashback_stats(date_from, date_to=None):
        if date_to:
            cur.execute(
                """SELECT COUNT(*), COALESCE(SUM(amount), 0)
                   FROM cashback_requests
                   WHERE status IN ('paid') AND LEFT(COALESCE(paid_at,updated_at), 10) BETWEEN ? AND ?""",
                (date_from, date_to)
            )
        else:
            cur.execute(
                """SELECT COUNT(*), COALESCE(SUM(amount), 0)
                   FROM cashback_requests
                   WHERE status IN ('paid') AND LEFT(COALESCE(paid_at,updated_at), 10) = ?""",
                (date_from,)
            )
        return cur.fetchone()

    def pending_cashback(date_from=None):
        if date_from:
            cur.execute(
                "SELECT COUNT(*) FROM cashback_requests WHERE status = 'pending' AND LEFT(created_at, 10) = ?",
                (date_from,)
            )
        else:
            cur.execute("SELECT COUNT(*) FROM cashback_requests WHERE status = 'pending'")
        return cur.fetchone()[0]

    def complaint_stats(date_from, date_to=None):
        if date_to:
            cur.execute(
                "SELECT COUNT(*) FROM complaints WHERE LEFT(created_at, 10) BETWEEN ? AND ?",
                (date_from, date_to)
            )
        else:
            cur.execute(
                "SELECT COUNT(*) FROM complaints WHERE LEFT(created_at, 10) = ?",
                (date_from,)
            )
        return cur.fetchone()[0]

    # Bugungi
    today_paid_count, today_paid_sum = cashback_stats(today)
    today_complaints = complaint_stats(today)
    today_pending = pending_cashback(today)

    # Haftalik
    week_paid_count, week_paid_sum = cashback_stats(week_start, today)
    week_complaints = complaint_stats(week_start, today)

    # Oylik
    month_paid_count, month_paid_sum = cashback_stats(month_start, today)
    month_complaints = complaint_stats(month_start, today)

    # Umumiy pending
    total_pending_cashback = pending_cashback()

    cur.execute("SELECT COUNT(*) FROM complaints WHERE status = 'pending'")
    total_pending_complaints = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM users")
    total_users = cur.fetchone()[0]

    conn.close()

    return {
        "today": {
            "paid_count": today_paid_count,
            "paid_sum": today_paid_sum,
            "complaints": today_complaints,
            "pending_cashback": today_pending,
        },
        "week": {
            "paid_count": week_paid_count,
            "paid_sum": week_paid_sum,
            "complaints": week_complaints,
        },
        "month": {
            "paid_count": month_paid_count,
            "paid_sum": month_paid_sum,
            "complaints": month_complaints,
        },
        "total": {
            "pending_cashback": total_pending_cashback,
            "pending_complaints": total_pending_complaints,
            "users": total_users,
        }
    }


def format_report(stats):
    def fmt(n):
        return f"{n:,}".replace(",", " ")

    t = stats["today"]
    w = stats["week"]
    m = stats["month"]
    total = stats["total"]

    return (
        "📊 Hisobot\n"
        f"🕗 {now_text()}\n\n"

        "📅 Bugun:\n"
        f"  💳 To'langan cashback: {t['paid_count']} ta — {fmt(t['paid_sum'])} so'm\n"
        f"  ⏳ Kutayotgan cashback: {t['pending_cashback']} ta\n"
        f"  📝 Shikoyatlar: {t['complaints']} ta\n\n"

        "📆 Shu hafta:\n"
        f"  💳 To'langan cashback: {w['paid_count']} ta — {fmt(w['paid_sum'])} so'm\n"
        f"  📝 Shikoyatlar: {w['complaints']} ta\n\n"

        "🗓 Shu oy:\n"
        f"  💳 To'langan cashback: {m['paid_count']} ta — {fmt(m['paid_sum'])} so'm\n"
        f"  📝 Shikoyatlar: {m['complaints']} ta\n\n"

        "📌 Umumiy kutayotganlar:\n"
        f"  ⏳ Cashback: {total['pending_cashback']} ta\n"
        f"  ⏳ Shikoyat: {total['pending_complaints']} ta\n"
        f"  👥 Jami foydalanuvchilar: {total['users']} ta"
    )


# =========================
# STATES
# =========================

class CashbackState(StatesGroup):
    waiting_screenshot = State()
    waiting_card = State()
    waiting_card_owner = State()


class ComplaintState(StatesGroup):
    waiting_negative_screenshot = State()
    waiting_text = State()
    waiting_problem_image = State()


class AdminReplyState(StatesGroup):
    waiting_custom_reply = State()
    waiting_template_edit = State()
    waiting_check_photo = State()
    waiting_free_reply = State()
    waiting_cashback_reply = State()


# =========================
# TEXTS
# =========================

UZ_START_TEXT = (
    "Assalomu alaykum 😊\n\n"
    "Bu bot orqali siz cashback olish uchun ariza yuborishingiz yoki mahsulot bo'yicha shikoyat qoldirishingiz mumkin.\n\n"
    "Kerakli bo'limni tanlang:"
)

RU_START_TEXT = (
    "Здравствуйте 😊\n\n"
    "Через этот бот вы можете подать заявку на cashback или оставить жалобу по товару.\n\n"
    "Выберите нужный раздел:"
)

UZ_CASHBACK_RULES = (
    "💰 Cashback olish shartlari\n\n"
    "Cashback faqat 5⭐ sharh qoldirilgan holatda beriladi.\n\n"
    "To'lov miqdori:\n\n"
    "1️⃣ Rasmli + 5⭐ ijobiy sharh uchun — 10 000 so'm\n\n"
    "2️⃣ Rasmsiz + 5⭐ ijobiy so'zli sharh uchun — 7 000 so'm\n\n"
    "3️⃣ Faqat 5⭐ baho uchun — 5 000 so'm\n\n"
    "📌 Cashback olish uchun 5⭐ sharh qoldirganingiz skrinshotini yuboring."
)

RU_CASHBACK_RULES = (
    "💰 Условия получения cashback\n\n"
    "Cashback выплачивается только за отзыв 5⭐.\n\n"
    "Сумма выплаты:\n\n"
    "1️⃣ Отзыв 5⭐ с фото и положительным текстом — 10 000 сум\n\n"
    "2️⃣ Отзыв 5⭐ без фото, но с положительным текстом — 7 000 сум\n\n"
    "3️⃣ Только оценка 5⭐ — 5 000 сум\n\n"
    "📌 Чтобы получить cashback, отправьте скриншот вашего отзыва 5⭐."
)

UZ_DELIVERY_TEXT = (
    "🚚 Yetkazib berish bo'yicha ma'lumot\n\n"
    "Buyurtmani yetkazib berish muddati va yetkazib berish jarayoni Uzum tomonidan boshqariladi.\n\n"
    "Sotuvchi yetkazib berish vaqtini tezlashtira olmaydi yoki kuryer ishiga aralasha olmaydi.\n\n"
    "Iltimos, buyurtmangiz holatini Uzum ilovasi orqali tekshiring:\n\n"
    "Uzum ilovasi → Buyurtmalarim → Kerakli buyurtma → Yetkazib berish holati\n\n"
    "Agar buyurtmangiz kechikayotgan bo'lsa, Uzum qo'llab-quvvatlash xizmatiga murojaat qiling."
)

RU_DELIVERY_TEXT = (
    "🚚 Информация по доставке\n\n"
    "Сроки и процесс доставки заказов контролируются сервисом Uzum.\n\n"
    "Продавец не может ускорить доставку или вмешиваться в работу курьера.\n\n"
    "Пожалуйста, проверьте статус заказа в приложении Uzum:\n\n"
    "Приложение Uzum → Мои заказы → Нужный заказ → Статус доставки\n\n"
    "Если заказ задерживается, обратитесь в службу поддержки Uzum."
)

UZ_COMPLAINT_PRE_TEXT = (
    "Sizda kelib chiqqan noqulayliklar uchun uzr so'raymiz.\n\n"
    "Muammoni 100% ijobiy hal qilishga yordam berishga harakat qilamiz.\n\n"
    "Iltimos, muammoni batafsil yozib yuboring."
)

RU_COMPLAINT_PRE_TEXT = (
    "Приносим извинения за доставленные неудобства.\n\n"
    "Мы постараемся помочь решить проблему максимально положительно.\n\n"
    "Пожалуйста, подробно опишите проблему."
)

ADMIN_TEMPLATES = {
    "apology": {
        "title_uz": "1️⃣ Uzr so'rash + ko'rib chiqamiz",
        "title_ru": "1️⃣ Извинение + рассмотрим",
        "uz": (
            "Assalomu alaykum.\n\n"
            "Sizda kelib chiqqan noqulayliklar uchun uzr so'raymiz. "
            "Murojaatingiz ko'rib chiqiladi va muammoni imkon qadar ijobiy hal qilishga yordam beramiz."
        ),
        "ru": (
            "Здравствуйте.\n\n"
            "Приносим извинения за доставленные неудобства. "
            "Ваше обращение будет рассмотрено, и мы постараемся помочь решить ситуацию максимально положительно."
        )
    },
    "order_screenshot": {
        "title_uz": "2️⃣ Buyurtma skrinshotini so'rash",
        "title_ru": "2️⃣ Попросить скриншот заказа",
        "uz": "Iltimos, buyurtmangiz skrinshotini yuboring. Buyurtma ma'lumotlari orqali holatni aniqlashtirib beramiz.",
        "ru": "Пожалуйста, отправьте скриншот вашего заказа. По данным заказа мы сможем уточнить ситуацию."
    },
    "product_photo": {
        "title_uz": "3️⃣ Mahsulot rasmini so'rash",
        "title_ru": "3️⃣ Попросить фото товара",
        "uz": "Iltimos, muammoli mahsulot rasmini yuboring. Shundan so'ng murojaatingizni batafsil ko'rib chiqamiz.",
        "ru": "Пожалуйста, отправьте фото проблемного товара. После этого мы подробнее рассмотрим ваше обращение."
    },
    "delivery": {
        "title_uz": "4️⃣ Yetkazib berish bo'yicha",
        "title_ru": "4️⃣ По доставке",
        "uz": (
            "Yetkazib berish jarayoni Uzum tomonidan boshqariladi. "
            "Sotuvchi yetkazib berish vaqtini tezlashtira olmaydi yoki kuryer ishiga aralasha olmaydi. "
            "Iltimos, buyurtma holatini Uzum ilovasidan tekshiring yoki Uzum qo'llab-quvvatlash xizmatiga murojaat qiling."
        ),
        "ru": (
            "Процесс доставки контролируется сервисом Uzum. "
            "Продавец не может ускорить доставку или вмешиваться в работу курьера. "
            "Пожалуйста, проверьте статус заказа в приложении Uzum или обратитесь в службу поддержки Uzum."
        )
    },
    "cashback": {
        "title_uz": "5️⃣ Cashback bo'yicha",
        "title_ru": "5️⃣ По cashback",
        "uz": "Cashback faqat shartlarga mos 5⭐ sharhlar uchun beriladi. Arizangiz tekshiriladi va shartlarga mos bo'lsa, to'lov amalga oshiriladi.",
        "ru": "Cashback выплачивается только за отзывы 5⭐, соответствующие условиям. Ваша заявка будет проверена, и если она соответствует условиям, выплата будет произведена."
    },
    "defect_return": {
        "title_uz": "6️⃣ Defekt mahsulot / qaytarish",
        "title_ru": "6️⃣ Дефектный товар / возврат",
        "uz": (
            "Assalomu alaykum.\n\n"
            "Sizda kelib chiqqan noqulayliklar uchun uzr so'raymiz. Sizga defekt mahsulot yetib borganga o'xshaydi.\n\n"
            "Iltimos, Uzum chat orqali biz bilan bog'laning. Biz sizga mahsulotni qaytarish uchun rozilik beramiz.\n\n"
            "Shundan so'ng mahsulotni olgan holatingizdagidek, barcha qismlari va elementlari bilan birga Uzum punktiga qaytarishingiz mumkin. "
            "Qaytarish vaqtida mahsulot defekt/brak ekanini ayting. Bu mahsulot qayta sotuvga chiqib ketmasligi uchun kerak.\n\n"
            "Mahsulot qabul qilingandan so'ng pulingiz Uzum tomonidan 100% qaytariladi.\n\n"
            "Noqulaylik uchun yana bir bor uzr so'raymiz."
        ),
        "ru": (
            "Здравствуйте.\n\n"
            "Приносим извинения за доставленные неудобства. Похоже, вам пришёл товар с дефектом.\n\n"
            "Пожалуйста, свяжитесь с нами через чат Uzum. Мы дадим согласие на возврат товара.\n\n"
            "После этого вы сможете вернуть товар в пункт Uzum в том же виде, в котором получили его, со всеми комплектующими и элементами. "
            "При возврате обязательно укажите, что товар имеет дефект/брак. Это нужно для того, чтобы товар не был повторно выставлен на продажу.\n\n"
            "После принятия возврата деньги будут возвращены вам со стороны Uzum в полном размере.\n\n"
            "Ещё раз приносим извинения за неудобства."
        )
    }
}



# =========================
# NEWX — boshqariladigan ikki tilli shablonlar
# =========================
from html import escape as html_escape
from string import Formatter

AUTO_DEFAULTS = {'approved': ('✅ Cashback tasdiqlandi!',
              '🎉 Hurmatli mijoz!\n'
              '\n'
              'Cashback olish uchun yuborgan arizangiz tekshirildi va tasdiqlandi.\n'
              '\n'
              '📋 Ariza: #{raqam}\n'
              '📦 Mahsulot: {mahsulot}\n'
              '💰 Cashback: {summa} so‘m\n'
              '💳 Karta: {karta}\n'
              '\n'
              'Tasdiqlangan cashback 3 kun ichida kartangizga o‘tkaziladi. To‘lov amalga oshirilgach, ushbu '
              'bot orqali sizga alohida xabar yuboramiz.\n'
              '\n'
              '💚 Ishonchingiz uchun rahmat!',
              '🎉 Уважаемый покупатель!\n'
              '\n'
              'Мы проверили и одобрили вашу заявку на кешбэк.\n'
              '\n'
              '📋 Заявка: #{raqam}\n'
              '📦 Товар: {mahsulot}\n'
              '💰 Кешбэк: {summa} сум\n'
              '💳 Карта: {karta}\n'
              '\n'
              'Одобренная сумма будет перечислена на вашу карту в течение 3 дней. После перевода мы отправим '
              'отдельное уведомление в этом боте.\n'
              '\n'
              '💚 Спасибо за доверие!'),
 'paid': ('💳 Cashback to‘landi',
          '💳 Hurmatli mijoz!\n'
          '\n'
          'Sizning cashback arizangiz bo‘yicha to‘lov amalga oshirildi.\n'
          '\n'
          '📋 Ariza: #{raqam}\n'
          '📦 Mahsulot: {mahsulot}\n'
          '💰 To‘langan summa: {summa} so‘m\n'
          '💳 Karta: {karta}\n'
          '📅 To‘lov sanasi: {sana}\n'
          '\n'
          'Iltimos, karta balansingizni tekshiring. Mablag‘ ko‘rinmasa, bank operatsiyasi aks etishini biroz '
          'tekshirib, so‘ng botdagi «Shikoyat qoldirish» bo‘limi orqali bizga murojaat qilishingiz mumkin.\n'
          '\n'
          '💚 Xaridingiz uchun rahmat!',
          '💳 Уважаемый покупатель!\n'
          '\n'
          'Кешбэк по вашей заявке выплачен.\n'
          '\n'
          '📋 Заявка: #{raqam}\n'
          '📦 Товар: {mahsulot}\n'
          '💰 Выплачено: {summa} сум\n'
          '💳 Карта: {karta}\n'
          '📅 Дата выплаты: {sana}\n'
          '\n'
          'Пожалуйста, проверьте баланс карты. Если поступление не отображается, обратитесь через раздел '
          '«Жалоба» в этом боте.\n'
          '\n'
          '💚 Спасибо за покупку!'),
 'no_photo': ('📷 Rasmli sharh yo‘q',
              '📷 Hurmatli mijoz!\n'
              '\n'
              'Arizangizni tekshirdik. Tanlagan cashback turi uchun rasmli sharh talab etiladi, lekin '
              'yuborgan ma’lumotlarda mahsulot rasmi ko‘rinmadi.\n'
              '\n'
              '✅ Nima qilish kerak? Uzum Market ilovasidagi sharhingizni tekshiring. Agar rasmli sharh uchun '
              'ariza topshirmoqchi bo‘lsangiz, mahsulot fotosuratini qo‘shing va sharh e’lon qilingach '
              '«Qoldirilgan sharhlar» bo‘limidan aniq skrinshot yuboring. Boshqa cashback turi uchun ariza '
              'topshirgan bo‘lsangiz, shu bot orqali murojaat qiling.\n'
              '\n'
              'Hozirgi ariza tasdiqlanmadi. Tushunganingiz uchun rahmat!',
              '📷 Уважаемый покупатель!\n'
              '\n'
              'Мы проверили заявку. Для выбранного типа кешбэка требуется отзыв с фотографией, однако на '
              'предоставленных материалах фото товара не видно.\n'
              '\n'
              '✅ Что делать? Проверьте отзыв в Uzum Market. Если подаёте заявку за отзыв с фото, добавьте '
              'реальную фотографию и после публикации отправьте чёткий скриншот из раздела «Оставленные '
              'отзывы». Если вы выбрали другой тип кешбэка, свяжитесь с нами через бот.\n'
              '\n'
              'Текущая заявка не одобрена. Спасибо за понимание!'),
 'bad': ('📸 Skrinshot noto‘g‘ri',
         '📸 Hurmatli mijoz!\n'
         '\n'
         'Arizangizga biriktirilgan skrinshotdan sharhingizni to‘liq tekshira olmadik: mahsulot, sharh yoki '
         'unga ilova qilingan foto yetarlicha aniq ko‘rinmagan.\n'
         '\n'
         '✅ To‘g‘ri skrinshot olish uchun:\n'
         '1. Uzum Market ilovasini oching.\n'
         '2. Profil → «Qoldirilgan sharhlar» bo‘limiga kiring.\n'
         '3. Tegishli mahsulot sharhini oching.\n'
         '4. Mahsulot nomi va rasmli sharh aniq ko‘rinadigan to‘liq skrinshot oling.\n'
         '5. Bot orqali qayta murojaat qiling.\n'
         '\n'
         '❌ Hozirgi ariza tasdiqlanmadi. Yordamingiz uchun rahmat!',
         '📸 Уважаемый покупатель!\n'
         '\n'
         'По приложенному скриншоту мы не смогли полностью проверить отзыв: товар, отзыв или фотография '
         'видны недостаточно чётко.\n'
         '\n'
         '✅ Как сделать правильный скриншот:\n'
         '1. Откройте Uzum Market.\n'
         '2. Перейдите в профиль → «Оставленные отзывы».\n'
         '3. Откройте отзыв о нужном товаре.\n'
         '4. Сделайте полный скриншот, где чётко видны товар и отзыв с фотографией.\n'
         '5. Подайте заявку повторно.\n'
         '\n'
         '❌ Текущая заявка не одобрена. Спасибо!'),
 'unpublished': ('🕒 Sharh e’lon qilinmagan',
                 '🕒 Hurmatli mijoz!\n'
                 '\n'
                 'Arizangizni tekshirish vaqtida sharhingiz Uzum Marketda e’lon qilinganini tasdiqlay '
                 'olmadik. Sharh hali moderatsiyada bo‘lishi mumkin.\n'
                 '\n'
                 '✅ Iltimos, ilovadagi sharh holatini tekshiring. E’lon qilingach, «Qoldirilgan sharhlar» '
                 'bo‘limidan mahsulot va sharh aniq ko‘rinadigan yangi skrinshot oling va qayta murojaat '
                 'qiling.\n'
                 '\n'
                 '❌ Hozirgi ariza tasdiqlanmadi. Tushunganingiz uchun rahmat!',
                 '🕒 Уважаемый покупатель!\n'
                 '\n'
                 'При проверке нам не удалось подтвердить публикацию вашего отзыва на Uzum Market. Возможно, '
                 'отзыв ещё находится на модерации.\n'
                 '\n'
                 '✅ Проверьте статус отзыва. После публикации сделайте скриншот из раздела «Оставленные '
                 'отзывы», где видны товар и отзыв, и подайте заявку повторно.\n'
                 '\n'
                 '❌ Текущая заявка не одобрена. Спасибо за понимание!'),
 'wrong': ('🏪 Boshqa do‘kon mahsuloti',
           '🏪 Hurmatli mijoz!\n'
           '\n'
           'Tekshiruv natijasida taqdim etilgan xarid NEWX do‘koniga tegishli ekanini tasdiqlay olmadik.\n'
           '\n'
           '📌 Cashback dasturi NEWX do‘konining aksiyada qatnashayotgan mahsulotlariga amal qiladi.\n'
           '\n'
           '✅ Uzum Market buyurtmangizda sotuvchi nomini tekshiring. Agar mahsulot NEWX do‘konidan olingan '
           'bo‘lsa, buyurtma va sharh ma’lumotlarini aniqlashtirish uchun «Shikoyat qoldirish» bo‘limiga '
           'yozing.\n'
           '\n'
           'Hozirgi ariza tasdiqlanmadi. Rahmat!',
           '🏪 Уважаемый покупатель!\n'
           '\n'
           'При проверке не удалось подтвердить, что покупка оформлена в магазине NEWX.\n'
           '\n'
           '📌 Программа кешбэка действует для участвующих в акции товаров магазина NEWX.\n'
           '\n'
           '✅ Проверьте продавца в заказе Uzum Market. Если покупка была в NEWX, обратитесь в раздел '
           '«Оставить жалобу» и приложите данные заказа и отзыва.\n'
           '\n'
           'Текущая заявка не одобрена. Спасибо!'),
 'duplicate': ('🔁 Takroriy ariza',
               '🔁 Hurmatli mijoz!\n'
               '\n'
               'Tekshiruvga ko‘ra, aynan ushbu sharh bo‘yicha ilgari cashback arizasi yuborilgan yoki '
               'cashback to‘lab berilgan.\n'
               '\n'
               '📌 Bitta sharh uchun cashback faqat bir marta beriladi. Shu sababli takroriy arizani '
               'tasdiqlay olmaymiz.\n'
               '\n'
               'Agar bu boshqa xarid yoki boshqa sharh bo‘lsa, botdagi «Shikoyat qoldirish» bo‘limida '
               'farqini tushuntirib, tegishli ma’lumotlarni yuboring.\n'
               '\n'
               '❌ Hozirgi arizangiz rad etildi. Tushunganingiz uchun rahmat!',
               '🔁 Уважаемый покупатель!\n'
               '\n'
               'Проверка показала, что по этому отзыву заявка уже подавалась либо кешбэк был выплачен.\n'
               '\n'
               '📌 За один отзыв кешбэк предоставляется только один раз, поэтому повторную заявку одобрить '
               'нельзя.\n'
               '\n'
               'Если это другая покупка или отдельный отзыв, объясните ситуацию в разделе «Жалоба» и '
               'приложите необходимые сведения.\n'
               '\n'
               '❌ Текущая заявка отклонена. Спасибо!'),
 'expired': ('⏰ Ariza muddati o‘tgan',
             '⏰ Hurmatli mijoz!\n'
             '\n'
             'Arizangizni ko‘rib chiqdik. Dasturimiz shartlariga ko‘ra, rasmli sharh e’lon qilingan kundan '
             'boshlab 3 kun ichida cashback arizasi yuborilishi kerak.\n'
             '\n'
             'Tekshiruvga ko‘ra, ariza ushbu muddatdan keyin yuborilgan. Shuning uchun uni tasdiqlay '
             'olmadik.\n'
             '\n'
             'Keyingi xaridlarda sharh e’lon qilingan sanani hisobga olishingizni so‘raymiz. Agar sana '
             'noto‘g‘ri aniqlangan deb o‘ylasangiz, shikoyat bo‘limi orqali dalil yuborishingiz mumkin.\n'
             '\n'
             '💚 Tushunganingiz uchun rahmat!',
             '⏰ Уважаемый покупатель!\n'
             '\n'
             'По правилам программы заявку на кешбэк нужно отправить в течение 3 дней с даты публикации '
             'отзыва с фотографией.\n'
             '\n'
             'Проверка показала, что заявка подана позже установленного срока, поэтому она не одобрена.\n'
             '\n'
             'При следующих покупках учитывайте дату публикации. Если считаете, что дата определена неверно, '
             'отправьте подтверждение через раздел «Жалоба».\n'
             '\n'
             '💚 Спасибо за понимание!'),
 'rejected': ('❌ Ariza rad etildi',
              '❗ Hurmatli mijoz!\n'
              '\n'
              'NEWX do‘koniga yuborgan cashback arizangiz tekshirildi, biroq quyidagi sabab bilan '
              'tasdiqlanmadi:\n'
              '\n'
              '📌 Sabab: {sabab}\n'
              '\n'
              'Agar qarorda xatolik bor deb hisoblasangiz, «Shikoyat qoldirish» bo‘limi orqali bizga '
              'murojaat qiling. Ma’lumotlarni qayta tekshirishga yordam beramiz.\n'
              '\n'
              'Tushunganingiz uchun rahmat!',
              '❗ Уважаемый покупатель!\n'
              '\n'
              'Мы проверили вашу заявку на кешбэк NEWX, но не смогли её одобрить по следующей причине:\n'
              '\n'
              '📌 Причина: {sabab}\n'
              '\n'
              'Если вы считаете решение ошибочным, обратитесь через раздел «Оставить жалобу» — мы поможем '
              'повторно проверить информацию.\n'
              '\n'
              'Спасибо за понимание!'),
 'received': ('📩 Shikoyat qabul qilindi',
              '📩 Hurmatli mijoz!\n'
              '\n'
              'Murojaatingiz muvaffaqiyatli qabul qilindi va tegishli do‘kon mas’uliga yuborildi.\n'
              '\n'
              '📋 Murojaat raqami: #{raqam}\n'
              '📌 Holati: Yangi murojaat\n'
              '\n'
              'Masalani ko‘rib chiqamiz. Qo‘shimcha ma’lumot zarur bo‘lsa, shu bot orqali siz bilan '
              'bog‘lanamiz. Yuzaga kelgan noqulaylik uchun uzr so‘raymiz.\n'
              '\n'
              '💚 Sabringiz uchun rahmat!',
              '📩 Уважаемый покупатель!\n'
              '\n'
              'Ваше обращение принято и передано ответственному сотруднику выбранного магазина.\n'
              '\n'
              '📋 Номер обращения: #{raqam}\n'
              '📌 Статус: Новое обращение\n'
              '\n'
              'Мы изучим ситуацию. При необходимости запросим дополнительные сведения через этот бот. '
              'Приносим извинения за неудобства.\n'
              '\n'
              '💚 Спасибо за терпение!'),
 'processing': ('⏳ Shikoyat ko‘rib chiqilmoqda',
                '⏳ Hurmatli mijoz!\n'
                '\n'
                'Sizning murojaatingiz mas’ul xodimimiz tomonidan ko‘rib chiqilmoqda.\n'
                '\n'
                '📋 Murojaat raqami: #{raqam}\n'
                '\n'
                'Hozirda holatni tekshirib, mavjud yechimlarni aniqlayapmiz. Zarur bo‘lsa, qo‘shimcha rasm, '
                'video yoki xarid ma’lumotlarini shu bot orqali so‘raymiz. Natija haqida shu yerda xabar '
                'beramiz.\n'
                '\n'
                '💚 Hamkorligingiz uchun rahmat!',
                '⏳ Уважаемый покупатель!\n'
                '\n'
                'Ваше обращение рассматривается ответственным сотрудником.\n'
                '\n'
                '📋 Номер обращения: #{raqam}\n'
                '\n'
                'Мы проверяем ситуацию и возможные решения. При необходимости запросим фото, видео или '
                'информацию о покупке в этом боте. О результате сообщим здесь же.\n'
                '\n'
                '💚 Спасибо за сотрудничество!'),
 'resolved': ('✅ Shikoyat hal qilindi',
              '✅ Hurmatli mijoz!\n'
              '\n'
              'Sizning murojaatingiz ko‘rib chiqildi va mas’ul xodim tomonidan hal qilingan deb belgilandi.\n'
              '\n'
              '📋 Murojaat raqami: #{raqam}\n'
              '\n'
              'Iltimos, muammo haqiqatdan ham bartaraf etilganini tekshirib ko‘ring. Agar yordam yetarli '
              'bo‘lmagan yoki muammo davom etayotgan bo‘lsa, shu bot orqali bizga yozing — masalani qayta '
              'ko‘rib chiqamiz.\n'
              '\n'
              '💚 Fikr-mulohazangiz biz uchun muhim!',
              '✅ Уважаемый покупатель!\n'
              '\n'
              'Ваше обращение рассмотрено и отмечено сотрудником как решённое.\n'
              '\n'
              '📋 Номер обращения: #{raqam}\n'
              '\n'
              'Проверьте, устранена ли проблема. Если помощь не решила вопрос, напишите нам через этот бот — '
              'мы вернёмся к рассмотрению.\n'
              '\n'
              '💚 Ваше мнение важно для нас!'),
 'closed': ('📁 Shikoyat yopildi',
            '📁 Hurmatli mijoz!\n'
            '\n'
            'Sizning murojaatingiz bo‘yicha ko‘rib chiqish yakunlandi.\n'
            '\n'
            '📋 Murojaat raqami: #{raqam}\n'
            '📌 Holati: Yopilgan\n'
            '\n'
            'Murojaat jarayonida hamkorlik qilganingiz uchun rahmat. Agar shu masala bo‘yicha yana yordam '
            'kerak bo‘lsa, bot orqali yozing yoki murojaatni qayta ochish uchun bizga xabar bering.\n'
            '\n'
            '💚 Bizni tanlaganingiz uchun rahmat!',
            '📁 Уважаемый покупатель!\n'
            '\n'
            'Рассмотрение вашего обращения завершено.\n'
            '\n'
            '📋 Номер обращения: #{raqam}\n'
            '📌 Статус: Закрыто\n'
            '\n'
            'Спасибо за сотрудничество. Если помощь по этому вопросу понадобится снова, напишите нам через '
            'бот или попросите повторно открыть обращение.\n'
            '\n'
            '💚 Спасибо за доверие!'),
 'new': ('🔄 Shikoyat qayta ochildi',
         '🔄 Hurmatli mijoz!\n'
         '\n'
         'Murojaatingiz qayta ochildi va mas’ul xodimga yuborildi.\n'
         '\n'
         '📋 Murojaat raqami: #{raqam}\n'
         '📌 Holati: Qayta ko‘rib chiqilmoqda\n'
         '\n'
         'Muammo to‘liq hal bo‘lmagani uchun afsusdamiz. Vaziyatni yana o‘rganamiz. Zarur bo‘lsa, qo‘shimcha '
         'ma’lumotlarni shu bot orqali yuborishingiz mumkin.\n'
         '\n'
         '💚 Sabringiz uchun rahmat!',
         '🔄 Уважаемый покупатель!\n'
         '\n'
         'Ваше обращение повторно открыто.\n'
         '\n'
         '📋 Номер обращения: #{raqam}\n'
         '📌 Статус: Повторное рассмотрение\n'
         '\n'
         'Нам жаль, что проблема ещё не решена полностью. Мы вновь изучим ситуацию. При необходимости '
         'отправьте дополнительные сведения в этом боте.\n'
         '\n'
         '💚 Спасибо за терпение!'),
 'complaint_rejected': ('❌ Shikoyatni yopish',
                        '❗ Hurmatli mijoz!\n'
                        '\n'
                        'NEWX do‘koniga yuborgan #{raqam} raqamli murojaatingiz ko‘rib chiqildi. Hozircha '
                        'uni qanoatlantirish imkoni bo‘lmadi.\n'
                        '\n'
                        'Agar sizda qo‘shimcha foto, video yoki xarid hujjatlari bo‘lsa, botimiz orqali '
                        'yangi murojaat yuboring. Vaziyatni qayta o‘rganishga tayyormiz.\n'
                        '\n'
                        'Tushunganingiz uchun rahmat!',
                        '❗ Уважаемый покупатель!\n'
                        '\n'
                        'Ваше обращение №{raqam} в магазин NEWX рассмотрено. К сожалению, сейчас мы не можем '
                        'удовлетворить запрос.\n'
                        '\n'
                        'Если у вас есть дополнительные фото, видео или сведения о покупке, отправьте новое '
                        'обращение через бот. Мы готовы повторно изучить ситуацию.\n'
                        '\n'
                        'Спасибо за понимание!'),
 'cash_received': ('📩 Cashback arizasi qabul qilindi',
                   '✅ Hurmatli mijoz!\n'
                   '\n'
                   'NEWX do‘koniga yuborgan cashback arizangiz #{raqam} qabul qilindi.\n'
                   '\n'
                   '📦 Mahsulot: {mahsulot}\n'
                   '💰 So‘ralgan cashback: {summa} so‘m\n'
                   '\n'
                   'Arizangiz tekshiriladi. Natijasi haqida shu bot orqali xabar yuboramiz. Ko‘rib chiqish '
                   'muddati — 3 kungacha.\n'
                   '\n'
                   '💚 Ishonchingiz uchun rahmat!',
                   '✅ Уважаемый покупатель!\n'
                   '\n'
                   'Ваша заявка на кешбэк NEWX №{raqam} получена.\n'
                   '\n'
                   '📦 Товар: {mahsulot}\n'
                   '💰 Запрошенный кешбэк: {summa} сум\n'
                   '\n'
                   'Мы проверим заявку и сообщим результат в этом боте. Срок рассмотрения — до 3 дней.\n'
                   '\n'
                   '💚 Спасибо за доверие!')}
COMPLAINT_DEFAULTS = [('👤 Telegram lichkasini so‘rash',
  'Assalomu alaykum! Murojaatingiz bo‘yicha siz bilan batafsil bog‘lanmoqchimiz. Iltimos, Telegram '
  'username’ingizni (@username) yuboring. Agar username bo‘lmasa, shu bot orqali javob qaytarishingiz '
  'mumkin. Telefon raqamingizni yuborishingiz shart emas. Rahmat!',
  'Здравствуйте! Хотим подробно разобраться с вашим обращением. Пожалуйста, отправьте ваш Telegram username '
  '(@username). Если его нет, отвечайте прямо в этом боте. Указывать номер телефона необязательно. Спасибо!'),
 ('🧾 Xarid chekini so‘rash',
  'Assalomu alaykum! Xaridingizni tekshirish uchun Uzum Market buyurtma raqamini yoki xarid cheki '
  'skrinshotini yuboring. Skrinshotda buyurtma va mahsulot ko‘rinsa kifoya. Bank karta ma’lumotlari kabi '
  'shaxsiy ma’lumotlarni yashirishingiz mumkin. Rahmat!',
  'Здравствуйте! Для проверки покупки отправьте номер заказа Uzum Market либо скриншот чека. Достаточно, '
  'чтобы были видны заказ и товар. Личные платёжные данные можно скрыть. Спасибо!'),
 ('📸 Foto yoki video so‘rash',
  'Assalomu alaykum! Muammoni aniqroq o‘rganishimiz uchun mahsulotdagi nosozlikni ko‘rsatadigan foto yoki '
  'qisqa video yuboring. Iltimos, mahsulot va muammo aniq ko‘rinsin. Imkon bo‘lsa, muammo qachon yuzaga '
  'kelishini ham yozing. Rahmat!',
  'Здравствуйте! Чтобы точнее разобраться в ситуации, пришлите фото или короткое видео неисправности. '
  'Пожалуйста, покажите сам товар и проблему. По возможности уточните, когда она возникает. Спасибо!'),
 ('🔄 Qaytarishga rozilik',
  'Assalomu alaykum! Murojaatingizni ko‘rib chiqdik, mahsulotni qaytarishga rozimiz. Uni Uzum Market '
  'topshirish punktiga barcha aksessuarlari va mavjud qadoqlari bilan olib boring. Xodimga mahsulotda '
  'nosozlik borligini ayting. Qaytarish va pulni qaytarish Uzum Market tartibi bo‘yicha amalga oshiriladi. '
  'Savol bo‘lsa, shu bot orqali yozing.',
  'Здравствуйте! Мы рассмотрели ваше обращение и согласны принять товар на возврат. Передайте его в пункт '
  'выдачи Uzum Market со всеми аксессуарами и имеющейся упаковкой. Сообщите сотруднику о неисправности. '
  'Возврат товара и средств оформляется по правилам Uzum Market. Если возникнут вопросы, напишите в этот '
  'бот.'),
 ('🔋 Batareya tez tugayapti',
  'Assalomu alaykum! Batareya tez tugayotgani haqidagi murojaatingizni oldik. Iltimos, qurilmani to‘liq '
  'zaryadlab, odatiy foydalanishda qancha vaqtda quvvati kamayishini tekshiring. Zaryadlash boshlangan va '
  'tugagan vaqtni ham yozib yuboring. Agar muammo davom etsa, holatni aks ettiruvchi rasm yoki video '
  'yuboring — qo‘shimcha tekshiramiz.',
  'Здравствуйте! Получили сообщение о быстром разряде батареи. Полностью зарядите устройство и проверьте, '
  'как быстро уменьшается заряд при обычном использовании. Укажите время зарядки и разрядки. Если проблема '
  'сохраняется, пришлите фото или видео — мы рассмотрим ситуацию подробнее.'),
 ('🔌 Mahsulot zaryad olmayapti',
  'Assalomu alaykum! Zaryadlashdagi muammoni tekshirib ko‘raylik. Iltimos, mos kabel va adapter bilan ulab '
  'ko‘ring, portda chang yoki shikast yo‘qligini tashqi tomondan tekshiring. Portga metall buyum tiqmang. '
  'Boshqa mos kabel bilan ham ishlamasa, muammoning qisqa videosini yuboring. Sizga keyingi yechimni '
  'aytamiz.',
  'Здравствуйте! Давайте проверим проблему с зарядкой. Попробуйте совместимые кабель и адаптер, осмотрите '
  'разъём снаружи на загрязнения или повреждения. Не вставляйте металлические предметы в разъём. Если '
  'зарядка не идёт и с другим совместимым кабелем, отправьте короткое видео — подскажем дальнейшие '
  'действия.'),
 ('🎧 Naushnikning bir tomoni ishlamayapti',
  'Assalomu alaykum! Naushnikning bir tomoni ishlamayotganini tushundik. Iltimos, ikkala naushnikni ham '
  'g‘ilofida to‘liq zaryadlang, telefondagi Bluetooth ro‘yxatidan qurilmani o‘chirib, qayta ulang. Agar '
  'muammo saqlansa, qaysi tomoni ishlamayotganini va imkon bo‘lsa qisqa videoni yuboring. Qaytarish '
  'masalasini ham ko‘rib chiqamiz.',
  'Здравствуйте! Понимаем, что один наушник не работает. Полностью зарядите оба наушника в кейсе, удалите '
  'устройство из списка Bluetooth на телефоне и подключите заново. Если это не поможет, уточните, какая '
  'сторона не работает, и по возможности пришлите короткое видео. Мы также рассмотрим вопрос возврата.'),
 ('⌚ Soat telefonga ulanmayapti',
  'Assalomu alaykum! Soat ulanmayotgan bo‘lsa, iltimos, soat va telefonda Bluetooth yoqilganini tekshiring. '
  'Soat uchun ko‘rsatilgan mos ilova orqali ulanishga harakat qiling; telefonning oddiy Bluetooth menyusidan '
  'ulash har doim ham yetarli bo‘lmaydi. Soat modeli, telefon modeli va ekranda chiqqan xatoni yuboring. '
  'Shunga qarab aniq yordam beramiz.',
  'Здравствуйте! Если часы не подключаются, проверьте Bluetooth на часах и телефоне. Попробуйте подключение '
  'через приложение, предусмотренное для модели часов: обычного меню Bluetooth может быть недостаточно. '
  'Укажите модель часов, телефона и ошибку на экране — подскажем точные шаги.'),
 ('📦 Noto‘g‘ri mahsulot kelgan',
  'Assalomu alaykum! Buyurtmangizda noto‘g‘ri mahsulot kelgani uchun uzr so‘raymiz. Iltimos, buyurtma '
  'raqamini, kelgan mahsulot rasmini va qadoqdagi yorliq rasmini yuboring. Ma’lumotlarni tekshirib, Uzum '
  'Market orqali almashtirish yoki qaytarishning mavjud tartibini tushuntiramiz.',
  'Здравствуйте! Приносим извинения за неверно доставленный товар. Отправьте номер заказа, фото полученного '
  'товара и этикетки на упаковке. Мы проверим информацию и подскажем доступный порядок возврата или обмена '
  'через Uzum Market.'),
 ('🧩 To‘plam to‘liq emas',
  'Assalomu alaykum! To‘plamdagi yetishmayotgan qism haqida xabar berganingiz uchun rahmat. Iltimos, quti '
  'ichidagi barcha buyumlarni bir joyga qo‘yib suratga oling va aynan qaysi element yetishmayotganini '
  'yozing. Buyurtma raqamini ham yuborsangiz, komplektatsiyani tekshirishimiz osonlashadi.',
  'Здравствуйте! Спасибо, что сообщили о неполном комплекте. Сфотографируйте все предметы из коробки вместе '
  'и уточните, какого именно элемента не хватает. По возможности добавьте номер заказа — это поможет нам '
  'проверить комплектацию.'),
 ('💔 Mahsulot shikastlangan',
  'Assalomu alaykum! Mahsulot shikastlangan holda kelgani uchun afsusdamiz. Iltimos, shikastlangan joyning '
  'aniq rasmini, mahsulotning umumiy ko‘rinishini va qadoq rasmini yuboring. Tekshiruvdan keyin Uzum Market '
  'orqali qaytarish tartibini tushuntirib beramiz.',
  'Здравствуйте! Нам жаль, что товар оказался повреждён. Пожалуйста, отправьте чёткое фото повреждения, '
  'общее фото товара и упаковки. После проверки объясним порядок возврата через Uzum Market.'),
 ('🙏 Noqulaylik uchun uzr',
  'Assalomu alaykum! Yuzaga kelgan noqulaylik uchun uzr so‘raymiz. Murojaatingizni e’tiborsiz qoldirmaymiz: '
  'holatni tekshirib, mavjud yechimlar haqida aynan shu bot orqali ma’lumot beramiz. Sabr-toqatingiz va '
  'tushunishingiz uchun rahmat.',
  'Здравствуйте! Приносим извинения за доставленные неудобства. Мы внимательно рассмотрим ваше обращение и '
  'сообщим о возможных решениях прямо в этом боте. Спасибо за терпение и понимание.'),
 ('✅ Muammo hal bo‘lganini so‘rash',
  'Assalomu alaykum! Oldingi murojaatingiz bo‘yicha berilgan tavsiyalar yordam berdimi? Iltimos, muammo '
  'to‘liq hal bo‘lganini yoki hali ham saqlanayotganini yozing. Agar muammo davom etsa, sizga yordam '
  'berishni davom ettiramiz.',
  'Здравствуйте! Помогли ли рекомендации по вашему обращению? Пожалуйста, сообщите, решена ли проблема '
  'полностью или сохраняется. Если проблема осталась, мы продолжим помогать вам.')]
AUTO_CODES = {k:v[0] for k,v in AUTO_DEFAULTS.items()}


def init_newx_extensions():
    conn=db(); cur=conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS newx_templates (
       id BIGSERIAL PRIMARY KEY, code TEXT UNIQUE, scope TEXT NOT NULL,
       title TEXT NOT NULL, uz TEXT NOT NULL, ru TEXT NOT NULL,
       active INTEGER NOT NULL DEFAULT 1)""")
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='cashback_requests'")
    columns={x[0] for x in cur.fetchall()}
    if 'paid_at' not in columns:
        cur.execute("ALTER TABLE cashback_requests ADD COLUMN paid_at TEXT")
    for code, (title, uz, ru) in AUTO_DEFAULTS.items():
        cur.execute("INSERT INTO newx_templates(code,scope,title,uz,ru) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",(code,'auto',title,uz,ru))
    for i,(title,uz,ru) in enumerate(COMPLAINT_DEFAULTS):
        cur.execute("INSERT INTO newx_templates(code,scope,title,uz,ru) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",('complaint_default_'+str(i),'complaint',title,uz,ru))
    # NEWX mahsulotlari doimiy bazada: mavjud mahsulotlar ilk startda kiritiladi.
    cur.execute("""CREATE TABLE IF NOT EXISTS newx_products (
      product_key TEXT PRIMARY KEY, name_uz TEXT NOT NULL, name_ru TEXT NOT NULL,
      options_json TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1)""")
    for key, product in PRODUCTS.items():
        cur.execute("INSERT INTO newx_products(product_key,name_uz,name_ru,options_json,active) VALUES(?,?,?,?,1) ON CONFLICT DO NOTHING",
                    (key,product['uz'],product['ru'],json.dumps(product['options'],ensure_ascii=False)))
    conn.commit();conn.close()
    reload_newx_products()


def reload_newx_products():
    conn=db();rows=conn.execute('SELECT product_key,name_uz,name_ru,options_json,active FROM newx_products').fetchall();conn.close()
    PRODUCTS.clear()
    for key,uz,ru,option_text,active in rows:
        try:options=json.loads(option_text)
        except (TypeError,ValueError):options={}
        PRODUCTS[key]={'uz':uz,'ru':ru,'options':options,'active':bool(active)}


def update_newx_product(key, field, value):
    fields={'uz':'name_uz','ru':'name_ru','active':'active','options':'options_json'}
    if field not in fields:raise ValueError('Maydon noto‘g‘ri')
    if field=='options':value=json.dumps(value,ensure_ascii=False)
    conn=db();conn.execute(f'UPDATE newx_products SET {fields[field]}=? WHERE product_key=?',(value,key));conn.commit();conn.close()
    reload_newx_products()


def add_newx_product(uz,ru,options):
    key='custom_'+uuid.uuid4().hex[:12]
    conn=db();conn.execute('INSERT INTO newx_products(product_key,name_uz,name_ru,options_json,active) VALUES(?,?,?,?,1)',
                          (key,uz,ru,json.dumps(options,ensure_ascii=False)))
    conn.commit();conn.close();reload_newx_products();return key


def templates_for(scope):
    conn=db();cur=conn.execute('SELECT * FROM newx_templates WHERE scope=? AND active=1 ORDER BY id',(scope,))
    names=[c.name for c in cur.description];rows=cur.fetchall()
    conn.close();return [dict(zip(names,x)) for x in rows]


def find_template(tid=None,code=None):
    conn=db();cur=conn.execute('SELECT * FROM newx_templates WHERE '+('id=?' if tid is not None else 'code=?'),(tid if tid is not None else code,))
    names=[c.name for c in cur.description];row=cur.fetchone()
    conn.close();return dict(zip(names,row)) if row else None


def template_save(tid,field,value):
    if field not in {'title','uz','ru','active'}:raise ValueError(field)
    conn=db();conn.execute(f'UPDATE newx_templates SET {field}=? WHERE id=?',(value,tid));conn.commit();conn.close()


def template_create(title,uz,ru,scope='complaint'):
    conn=db();cur=conn.execute('INSERT INTO newx_templates(scope,title,uz,ru) VALUES(?,?,?,?) RETURNING id',(scope,title,uz,ru));i=cur.fetchone()[0];conn.commit();conn.close();return i


def render_notice(code,lang,item,reason=''):
    row=find_template(code=code)
    if not row:return ''
    raw=row.get('ru' if lang=='ru' else 'uz','')
    fields={
       'raqam':item.get('request_id') or item.get('complaint_id') or '—',
       'mahsulot':item.get('product_name') or '—',
       'dokon':'NEWX',
       'summa':f"{int(item.get('amount') or item.get('requested_amount') or 0):,}".replace(',', ' '),
       'sana':str(item.get('paid_at') or now_text())[:16],
       'karta':('•••• '+str(item.get('card_number') or '')[-4:]) if item.get('card_number') else '—',
       'sabab':reason or '—'
    }
    return re.sub(r'\{(raqam|mahsulot|dokon|summa|sana|karta|sabab)\}',lambda m:str(fields[m.group(1)]),raw)


# =========================
# NEWX — mahsulotlarni kodsiz boshqarish
# =========================
class ProductManageState(StatesGroup):
    new_uz=State()
    new_ru=State()
    new_amounts=State()
    edit_text=State()
    edit_amount=State()


def product_tiers_summary(options):
    labels={'photo_text':'📸 Rasmli + matnli','text_only':'📝 Matnli','stars_only':'⭐ Faqat baho'}
    return '\n'.join(f"{labels.get(key,key)}: {money(amount)}" for key,amount in options.items()) or 'Cashback turi kiritilmagan'


def product_manage_menu():
    choices=[('➕ Yangi mahsulot qo‘shish','np:new')]
    for key,product in PRODUCTS.items():
        status='' if product.get('active',True) else '⏸ '
        choices.append((status+product['uz'][:45],f'np:item:{key}'))
    return inline_choices(choices)


@dp.message(F.text=='📦 Mahsulotlar (NEWX)')
@dp.message(Command('mahsulotlar'))
async def np_admin_home(m:Message):
    if m.from_user.id!=ADMIN_ID:return
    await m.answer('📦 NEWX mahsulotlari. Qo‘shish yoki tahrirlash uchun tanlang:',reply_markup=product_manage_menu())


@dp.callback_query(F.data=='np:home')
async def np_admin_back(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    await c.message.answer('📦 Mahsulotlar:',reply_markup=product_manage_menu());await c.answer()


@dp.callback_query(F.data.startswith('np:item:'))
async def np_admin_item(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    key=c.data.split(':',2)[-1];p=PRODUCTS.get(key)
    if not p:return await c.answer('Mahsulot topilmadi',show_alert=True)
    lines=[f"📦 {p['uz']}",f"🇷🇺 {p['ru']}",f"Holati: {'Faol' if p.get('active',True) else 'Yashirilgan'}",'',product_tiers_summary(p['options'])]
    options=[('✏️ O‘zbekcha nom','np:edit:'+key+':uz'),('🇷🇺 Ruscha nom','np:edit:'+key+':ru'),('💰 Cashback turlari va summalari','np:tiers:'+key),
             ('⏸ Yashirish' if p.get('active',True) else '▶️ Faollashtirish','np:toggle:'+key),('⬅️ Ro‘yxat','np:home')]
    await c.message.answer('\n'.join(lines),reply_markup=inline_choices(options));await c.answer()


@dp.callback_query(F.data=='np:new')
async def np_start_new(c:CallbackQuery,state:FSMContext):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    await state.clear();await state.set_state(ProductManageState.new_uz)
    await c.message.answer('➕ Yangi mahsulotning O‘ZBEKCHA nomini yuboring. /cancel — bekor qilish');await c.answer()


@dp.message(ProductManageState.new_uz)
async def np_new_uz(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text or not m.text.strip():return await m.answer('Nomni matn shaklida yuboring.')
    await state.update_data(np_uz=m.text.strip()[:160]);await state.set_state(ProductManageState.new_ru)
    await m.answer('🇷🇺 Endi mahsulotning RUSCHA nomini yuboring:')


@dp.message(ProductManageState.new_ru)
async def np_new_ru(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text or not m.text.strip():return await m.answer('Nomni matn shaklida yuboring.')
    await state.update_data(np_ru=m.text.strip()[:160]);await state.set_state(ProductManageState.new_amounts)
    await m.answer('💰 Cashback summalarini kiriting. Har bir turi uchun bitta summa, yo‘q turga 0 yozing.\n\n'
                   'Tartib: rasmli+matnli, matnli, faqat baho\nMasalan: 10000,7000,5000\n'
                   'Faqat rasmli uchun: 10000,0,0\n\nSumma faqat butun son bo‘lsin.')


@dp.message(ProductManageState.new_amounts)
async def np_new_amounts(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    nums=[x.strip().replace(' ','') for x in (m.text or '').split(',')]
    if len(nums)!=3 or any(not x.isdecimal() for x in nums):return await m.answer('3 ta summani vergul bilan yozing. Masalan: 10000,7000,5000')
    v=[int(x) for x in nums]
    if not any(0<x<=10000000 for x in v) or any(x>10000000 for x in v):return await m.answer('Hech bo‘lmaganda bitta ijobiy summa kiriting (maks. 10 000 000).')
    opts={key:amt for key,amt in zip(('photo_text','text_only','stars_only'),v) if amt>0}
    d=await state.get_data();key=add_newx_product(d['np_uz'],d['np_ru'],opts);await state.clear()
    await m.answer('✅ Mahsulot qo‘shildi!\n'+d['np_uz']+'\n'+product_tiers_summary(opts),reply_markup=admin_main_keyboard())


@dp.callback_query(F.data.startswith('np:edit:'))
async def np_edit_name(c:CallbackQuery,state:FSMContext):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    _,_,key,field=c.data.split(':',3)
    if key not in PRODUCTS or field not in ('uz','ru'):return await c.answer('Mahsulot topilmadi',show_alert=True)
    await state.clear();await state.update_data(np_key=key,np_field=field)
    await state.set_state(ProductManageState.edit_text)
    await c.message.answer('✏️ Yangi '+('O‘ZBEKCHA' if field=='uz' else 'RUSCHA')+' nomni yuboring:');await c.answer()


@dp.message(ProductManageState.edit_text)
async def np_save_name(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text or not m.text.strip():return await m.answer('Nomni yozing.')
    d=await state.get_data();update_newx_product(d['np_key'],d['np_field'],m.text.strip()[:160]);await state.clear()
    await m.answer('✅ Mahsulot nomi o‘zgartirildi.',reply_markup=admin_main_keyboard())


@dp.callback_query(F.data.startswith('np:tiers:'))
async def np_tiers(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    key=c.data.split(':',2)[-1];p=PRODUCTS.get(key)
    if not p:return await c.answer('Mahsulot topilmadi',show_alert=True)
    names={'photo_text':'📸 Rasmli + matnli','text_only':'📝 Matnli','stars_only':'⭐ Faqat baho'}
    opts=[(f"{label}: {money(p['options'][tier]) if tier in p['options'] else 'mavjud emas'}",f'np:amount:{key}:{tier}') for tier,label in names.items()]
    opts.append(('⬅️ Mahsulot','np:item:'+key))
    await c.message.answer('💰 O‘zgartirish yoki yangi cashback turi qo‘shish uchun turini tanlang.\n'
                           'Turini o‘chirish uchun summa sifatida 0 kiriting.',reply_markup=inline_choices(opts));await c.answer()


@dp.callback_query(F.data.startswith('np:amount:'))
async def np_amount(c:CallbackQuery,state:FSMContext):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    _,_,key,tier=c.data.split(':',3)
    if key not in PRODUCTS or tier not in ('photo_text','text_only','stars_only'):return await c.answer('Mahsulot topilmadi',show_alert=True)
    await state.clear();await state.update_data(np_key=key,np_tier=tier)
    await state.set_state(ProductManageState.edit_amount)
    await c.message.answer('💰 Yangi cashback summasini so‘mda yozing (masalan, 7000).\n0 — bu cashback turini o‘chiradi.');await c.answer()


@dp.message(ProductManageState.edit_amount)
async def np_save_amount(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    v=(m.text or '').strip().replace(' ','')
    if not v.isdecimal() or int(v)>10000000:return await m.answer('0 dan 10 000 000 gacha butun son kiriting.')
    data=await state.get_data();key=data['np_key'];tier=data['np_tier'];opts=dict(PRODUCTS[key]['options']);amount=int(v)
    if amount:opts[tier]=amount
    else:opts.pop(tier,None)
    if not opts:return await m.answer('Mahsulotda kamida bitta cashback turi qolishi kerak. Boshqa summani yozing.')
    update_newx_product(key,'options',opts);await state.clear()
    await m.answer('✅ Cashback summasi saqlandi. Eski arizalardagi summalar o‘zgarmaydi.',reply_markup=admin_main_keyboard())


@dp.callback_query(F.data.startswith('np:toggle:'))
async def np_toggle(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    key=c.data.split(':',2)[-1];p=PRODUCTS.get(key)
    if not p:return await c.answer('Mahsulot topilmadi',show_alert=True)
    new=int(not p.get('active',True));update_newx_product(key,'active',new)
    await c.message.answer('✅ Mahsulot '+('faollashtirildi.' if new else 'mijoz menyusidan yashirildi.')+' Eski arizalar saqlanadi.',reply_markup=product_manage_menu());await c.answer()


class TemplateManageState(StatesGroup):
    title=State();uz=State();ru=State();edit=State();reject_reason=State()


def admin_main_keyboard():
    return ReplyKeyboardMarkup(keyboard=[
      [KeyboardButton(text='📋 Shablonlarni boshqarish')],
      [KeyboardButton(text='📊 Hisobot'),KeyboardButton(text='💳 To‘langanlar hisoboti')],
      [KeyboardButton(text='⚙️ Hisobot sozlamalari')],
      [KeyboardButton(text='📦 Mahsulotlar (NEWX)')],
    ],resize_keyboard=True)


def inline_choices(items):
    k=InlineKeyboardBuilder()
    for text,data in items:k.button(text=text,callback_data=data)
    k.adjust(1);return k.as_markup()


@dp.message(Command('cancel'))
async def newx_cancel(message:Message,state:FSMContext):
    if message.from_user.id!=ADMIN_ID:return
    await state.clear();await message.answer('Bekor qilindi.',reply_markup=admin_main_keyboard())

@dp.message(F.text=='📋 Shablonlarni boshqarish')
@dp.message(Command('shablon'))
async def newx_templates_main(message:Message):
    if message.from_user.id!=ADMIN_ID:return
    await message.answer('📋 Shablonlar bo‘limi. Qaysi turini boshqaramiz?',reply_markup=inline_choices([
       ('💰 Cashback va avtomatik javoblar','nt:scope:auto'),
       ('📩 Shikoyat shablonlari','nt:scope:complaint'),
       ('➕ Yangi shikoyat shabloni','nt:new')]))

@dp.callback_query(F.data.startswith('nt:scope:'))
async def newx_tpl_scope(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer('Ruxsat yo‘q',show_alert=True)
    scope=c.data.split(':')[-1];rows=templates_for(scope)
    buttons=[(x['title'][:53],f"nt:item:{x['id']}") for x in rows]
    if scope=='complaint':buttons.append(('➕ Yangi shablon','nt:new'))
    buttons.append(('⬅️ Orqaga','nt:home'))
    await c.message.answer('📋 Tahrirlash uchun shablonni tanlang:',reply_markup=inline_choices(buttons));await c.answer()

@dp.callback_query(F.data=='nt:home')
async def newx_tpl_home(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    await c.message.answer('Shablonlar:',reply_markup=inline_choices([('💰 Avtomatik','nt:scope:auto'),('📩 Shikoyat','nt:scope:complaint'),('➕ Yangi','nt:new')]));await c.answer()

@dp.callback_query(F.data.startswith('nt:item:'))
async def newx_tpl_item(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    t=find_template(tid=int(c.data.split(':')[-1]))
    if not t:return await c.answer('Shablon topilmadi',show_alert=True)
    preview=f"📋 {t['title']}\n\n🇺🇿 {t['uz']}\n\n🇷🇺 {t['ru']}"
    buttons=[('✏️ Nomi','nt:edit:'+str(t['id'])+':title'),('🇺🇿 O‘zbekcha matn','nt:edit:'+str(t['id'])+':uz'),('🇷🇺 Ruscha matn','nt:edit:'+str(t['id'])+':ru')]
    if t['scope']=='complaint':buttons.append(('🗑 O‘chirish','nt:delask:'+str(t['id'])))
    buttons.append(('⬅️ Ro‘yxat','nt:scope:'+t['scope']))
    await c.message.answer(preview[:4000],reply_markup=inline_choices(buttons));await c.answer()

@dp.callback_query(F.data.startswith('nt:edit:'))
async def newx_tpl_edit(c:CallbackQuery,state:FSMContext):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    _,_,tid,field=c.data.split(':');t=find_template(tid=int(tid))
    if not t or field not in ('title','uz','ru'):return await c.answer('Noto‘g‘ri tanlov',show_alert=True)
    await state.update_data(nt_id=int(tid),nt_field=field)
    await state.set_state(TemplateManageState.edit)
    await c.message.answer('✏️ Yangi matnni yuboring. Bekor qilish: /cancel');await c.answer()

@dp.message(TemplateManageState.edit)
async def newx_tpl_edit_save(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text or not m.text.strip():return await m.answer('Matn kiriting.')
    d=await state.get_data();template_save(d['nt_id'],d['nt_field'],m.text.strip());await state.clear()
    await m.answer('✅ Shablon bazaga saqlandi. Endi mijozlarga yangi matn yuboriladi.',reply_markup=admin_main_keyboard())

@dp.callback_query(F.data=='nt:new')
async def newx_tpl_new(c:CallbackQuery,state:FSMContext):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    await state.set_state(TemplateManageState.title)
    await c.message.answer('➕ Shablon nomini o‘zbekcha yozing:');await c.answer()

@dp.message(TemplateManageState.title)
async def newx_tpl_title(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text:return await m.answer('Nom yozing.')
    await state.update_data(nt_title=m.text.strip());await state.set_state(TemplateManageState.uz)
    await m.answer('🇺🇿 Shablonning O‘ZBEKCHA to‘liq matnini yuboring:')

@dp.message(TemplateManageState.uz)
async def newx_tpl_uz(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text:return await m.answer('Matn yuboring.')
    await state.update_data(nt_uz=m.text.strip());await state.set_state(TemplateManageState.ru)
    await m.answer('🇷🇺 Shablonning RUSCHA to‘liq matnini yuboring:')

@dp.message(TemplateManageState.ru)
async def newx_tpl_ru(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text:return await m.answer('Matn yuboring.')
    d=await state.get_data();i=template_create(d['nt_title'],d['nt_uz'],m.text.strip());await state.clear()
    await m.answer(f'✅ Yangi shablon #{i} saqlandi.',reply_markup=admin_main_keyboard())

@dp.callback_query(F.data.startswith('nt:delask:'))
async def newx_tpl_delask(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    i=int(c.data.split(':')[-1]);await c.message.answer('Rostdan ham shablonni o‘chirasizmi?',reply_markup=inline_choices([('✅ Ha','nt:delete:'+str(i)),('❌ Yo‘q','nt:item:'+str(i))]));await c.answer()

@dp.callback_query(F.data.startswith('nt:delete:'))
async def newx_tpl_delete(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    i=int(c.data.split(':')[-1]);t=find_template(tid=i)
    if not t or t['scope']!='complaint':return await c.answer('O‘chirib bo‘lmaydi',show_alert=True)
    template_save(i,'active',0);await c.message.answer('✅ Shablon yashirildi. Eski xabarlar saqlanadi.');await c.answer()


# Mijozga shikoyat shablonini avtomatik tilida yuborish
@dp.callback_query(F.data.startswith('nx:choose:'))
async def newx_choose_customer_template(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    i=c.data.split(':')[-1];rows=templates_for('complaint')
    await c.message.answer('📋 Shablon tanlang:',reply_markup=inline_choices([(r['title'][:50],f"nx:preview:{i}:{r['id']}") for r in rows]));await c.answer()

@dp.callback_query(F.data.startswith('nx:preview:'))
async def newx_preview_customer_template(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    _,_,cid,tid=c.data.split(':');item=get_complaint(cid);tpl=find_template(tid=int(tid))
    if not item or not tpl:return await c.answer('Ma’lumot topilmadi',show_alert=True)
    body=tpl['ru' if item['language']=='ru' else 'uz']
    await c.message.answer('Mijoz tili: '+item['language']+'\n\n'+body[:3500],reply_markup=inline_choices([('✅ Yuborish',f'nx:send:{cid}:{tid}'),('⬅️ Boshqasi',f'nx:choose:{cid}')]));await c.answer()

@dp.callback_query(F.data.startswith('nx:send:'))
async def newx_send_customer_template(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    _,_,cid,tid=c.data.split(':');item=get_complaint(cid);tpl=find_template(tid=int(tid))
    if not item or not tpl:return await c.answer('Ma’lumot topilmadi',show_alert=True)
    lang=item['language'];body=tpl['ru' if lang=='ru' else 'uz']
    try:await bot.send_message(item['telegram_id'],('✉️ Ответ NEWX по обращению:\n\n' if lang=='ru' else '✉️ NEWX murojaatingiz bo‘yicha javob:\n\n')+body,reply_markup=main_menu(lang))
    except Exception as e:return await c.answer('Yuborishda xatolik: '+str(e)[:70],show_alert=True)
    update_complaint_status(cid,'answered',body)
    await c.message.answer('✅ Mijozga '+lang+' tilida yuborildi.');await c.answer()


# Kunlik avtomatik hisobot sozlamasi PostgreSQL'da saqlanadi.
# Boshlang'ich holat: O'CHIQ (admin xohlasa yoqadi).
def init_report_settings():
    conn = db()
    try:
        cur = conn.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS newx_bot_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT NOT NULL
        )""")
        cur.execute("""INSERT INTO newx_bot_settings(setting_key, setting_value)
                       VALUES ('daily_auto_report', 'off')
                       ON CONFLICT (setting_key) DO NOTHING""")
        conn.commit()
    finally:
        conn.close()


def is_daily_report_enabled():
    conn = db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT setting_value FROM newx_bot_settings WHERE setting_key=?", ('daily_auto_report',))
        value = cur.fetchone()
        return bool(value and value[0] == 'on')
    finally:
        conn.close()


def set_daily_report_enabled(enabled: bool):
    conn = db()
    try:
        cur = conn.cursor()
        cur.execute("""INSERT INTO newx_bot_settings(setting_key, setting_value)
                       VALUES (?, ?)
                       ON CONFLICT (setting_key) DO UPDATE SET setting_value=EXCLUDED.setting_value""",
                    ('daily_auto_report', 'on' if enabled else 'off'))
        conn.commit()
    finally:
        conn.close()


def report_settings_keyboard():
    state = is_daily_report_enabled()
    return inline_choices([
        ('🔴 Kunlik avtomatik hisobot: O‘CHIQ' if not state else '🟢 Kunlik avtomatik hisobot: YOQIQ', 'nrs:toggle'),
        ('⬅️ Admin paneli', 'nrs:back')
    ])


@dp.message(F.text=='⚙️ Hisobot sozlamalari')
@dp.message(Command('hisobot_sozlamalari'))
async def newx_report_settings(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    await m.answer('⚙️ Hisobot sozlamalari\n\n'
                   'Kunlik hisobot har kuni soat 20:00 da yuboriladi, faqat YOQIQ bo‘lsa.\n'
                   'Oylik avtomatik hisobot har oyning 1-sanasida yuboriladi.\n'
                   'Qo‘lda hisobot olish doim ishlaydi.',
                   reply_markup=report_settings_keyboard())


@dp.callback_query(F.data=='nrs:toggle')
async def newx_toggle_daily_report(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return await c.answer('Ruxsat yo‘q', show_alert=True)
    enabled = not is_daily_report_enabled()
    set_daily_report_enabled(enabled)
    await c.message.edit_reply_markup(reply_markup=report_settings_keyboard())
    await c.answer('✅ Kunlik avtomatik hisobot ' + ('yoqildi' if enabled else 'o‘chirildi'), show_alert=True)


@dp.callback_query(F.data=='nrs:back')
async def newx_report_settings_back(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return await c.answer('Ruxsat yo‘q', show_alert=True)
    await c.message.answer('⚙️ NEWX admin paneli', reply_markup=admin_main_keyboard())
    await c.answer()


@dp.message(F.text=='📊 Hisobot')
async def newx_quick_report(m:Message):
    if m.from_user.id!=ADMIN_ID:return
    await m.answer(format_report(get_report_stats()),reply_markup=admin_main_keyboard())

@dp.message(F.text=='💳 To‘langanlar hisoboti')
async def newx_paid_menu(m:Message):
    if m.from_user.id!=ADMIN_ID:return
    await m.answer('💳 Qaysi davr uchun faqat TO‘LANGAN cashback summalarini ko‘ramiz?',reply_markup=inline_choices([('Bugun','nr:today'),('Shu oy','nr:month'),('O‘tgan oy','nr:prev'),('Barcha davr','nr:all')]))

def paid_report(period):
    nowdt=datetime.now(UZ_TZ);a=b=None
    if period=='today': a=nowdt.strftime('%Y-%m-%d'); b=a
    elif period=='month': a=nowdt.replace(day=1).strftime('%Y-%m-%d');b=nowdt.strftime('%Y-%m-%d')
    elif period=='prev':
        first=nowdt.replace(day=1);last=first-timedelta(days=1)
        a=last.replace(day=1).strftime('%Y-%m-%d');b=last.strftime('%Y-%m-%d')
    conn=db();cur=conn.cursor()
    if a:cur.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM cashback_requests WHERE status='paid' AND LEFT(COALESCE(paid_at,updated_at), 10) BETWEEN ? AND ?",(a,b))
    else:cur.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM cashback_requests WHERE status='paid'")
    n,v=cur.fetchone();conn.close()
    return f'📊 NEWX — to‘langan cashback\n📅 Davr: {a+" — "+b if a else "Barcha davr"}\n✅ To‘langan arizalar: {n} ta\n💳 Jami: {money(v)}'

@dp.callback_query(F.data.startswith('nr:'))
async def newx_paid_report(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID:return await c.answer()
    await c.message.answer(paid_report(c.data.split(':')[-1]));await c.answer()

async def newx_monthly_paid_report():
    if ADMIN_ID:await bot.send_message(ADMIN_ID,paid_report('prev'))

# =========================
# KEYBOARDS
# =========================

def lang_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="🇺🇿 O'zbekcha", callback_data="lang:uz")
    kb.button(text="🇷🇺 Русский", callback_data="lang:ru")
    kb.adjust(1)
    return kb.as_markup()


def main_menu(lang="uz"):
    if lang == "ru":
        return ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="💰 Получить cashback")],
                [KeyboardButton(text="📝 Оставить жалобу")],
                [KeyboardButton(text="🌐 Изменить язык")],
            ],
            resize_keyboard=True
        )
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💰 Cashback olish")],
            [KeyboardButton(text="📝 Shikoyat qoldirish")],
            [KeyboardButton(text="🌐 Tilni o'zgartirish")],
        ],
        resize_keyboard=True
    )


def cashback_paid_menu(lang="uz"):
    """To'landi xabaridan keyin chek so'rash tugmasi"""
    if lang == "ru":
        return ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="🧾 Запросить чек")],
                [KeyboardButton(text="💰 Получить cashback")],
                [KeyboardButton(text="📝 Оставить жалобу")],
                [KeyboardButton(text="🌐 Изменить язык")],
            ],
            resize_keyboard=True
        )
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧾 Chek so'rash")],
            [KeyboardButton(text="💰 Cashback olish")],
            [KeyboardButton(text="📝 Shikoyat qoldirish")],
            [KeyboardButton(text="🌐 Tilni o'zgartirish")],
        ],
        resize_keyboard=True
    )


def complaint_type_keyboard(lang="uz"):
    kb = InlineKeyboardBuilder()
    if lang == "ru":
        buttons = [
            ("📦 Качество товара", "quality"),
            ("🚚 Доставка", "delivery"),
            ("📦 Упаковка", "packaging"),
            ("👤 Связь с продавцом", "seller_contact"),
            ("📝 Другой вопрос", "other"),
        ]
    else:
        buttons = [
            ("📦 Mahsulot sifati", "quality"),
            ("🚚 Yetkazib berish", "delivery"),
            ("📦 Qadoqlash", "packaging"),
            ("👤 Sotuvchi bilan aloqa", "seller_contact"),
            ("📝 Boshqa masala", "other"),
        ]
    for text, value in buttons:
        kb.button(text=text, callback_data=f"complaint_type:{value}")
    kb.adjust(1)
    return kb.as_markup()


def negative_review_keyboard(lang="uz"):
    kb = InlineKeyboardBuilder()
    if lang == "ru":
        kb.button(text="✅ Да, оставил(а)", callback_data="negative_review:yes")
        kb.button(text="❌ Нет, ещё не оставлял(а)", callback_data="negative_review:no")
    else:
        kb.button(text="✅ Ha, qoldirganman", callback_data="negative_review:yes")
        kb.button(text="❌ Yo'q, hali qoldirmadim", callback_data="negative_review:no")
    kb.adjust(1)
    return kb.as_markup()


def skip_keyboard(lang="uz"):
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⏭ Пропустить" if lang == "ru" else "⏭ O'tkazib yuborish")]
        ],
        resize_keyboard=True
    )


def cashback_admin_keyboard(request_id):
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ 10 000 so'm", callback_data=f"cashback_approve:{request_id}:{CASHBACK_10000}")
    kb.button(text="✅ 7 000 so'm", callback_data=f"cashback_approve:{request_id}:{CASHBACK_7000}")
    kb.button(text="✅ 5 000 so'm", callback_data=f"cashback_approve:{request_id}:{CASHBACK_5000}")
    kb.button(text="✉️ Xabar yozish", callback_data=f"cashback_reply:{request_id}")
    kb.button(text="📸 Skrinshot noto'g'ri", callback_data=f"cashback_bad_screenshot:{request_id}")
    kb.button(text="🛍 Bizning do'konga tegishli emas", callback_data=f"cashback_wrong_shop:{request_id}")
    kb.button(text="❌ Rad etish", callback_data=f"cashback_reject:{request_id}")
    kb.adjust(1)
    return kb.as_markup()


def cashback_paid_keyboard(request_id):
    kb = InlineKeyboardBuilder()
    kb.button(text="💳 To'landi", callback_data=f"cashback_paid:{request_id}")
    return kb.as_markup()


def complaint_admin_keyboard(complaint_id):
    kb = InlineKeyboardBuilder()
    kb.button(text="✉️ Javob yozish", callback_data=f"complaint_reply:{complaint_id}")
    kb.button(text="📋 Shablon javoblar", callback_data=f"nx:choose:{complaint_id}")
    kb.button(text="✅ Ko'rib chiqildi", callback_data=f"complaint_done:{complaint_id}")
    kb.button(text="❌ Rad etish", callback_data=f"complaint_reject:{complaint_id}")
    kb.adjust(1)
    return kb.as_markup()


def template_list_keyboard(complaint_id):
    return inline_choices([(r['title'][:48],f"nx:preview:{complaint_id}:{r['id']}") for r in templates_for('complaint')])


def template_lang_keyboard(complaint_id, template_key, preferred_lang="uz"):
    kb = InlineKeyboardBuilder()
    if preferred_lang == "ru":
        kb.button(text="🇷🇺 Русский", callback_data=f"tpl_lang:{complaint_id}:{template_key}:ru")
        kb.button(text="🇺🇿 O'zbekcha", callback_data=f"tpl_lang:{complaint_id}:{template_key}:uz")
    else:
        kb.button(text="🇺🇿 O'zbekcha", callback_data=f"tpl_lang:{complaint_id}:{template_key}:uz")
        kb.button(text="🇷🇺 Русский", callback_data=f"tpl_lang:{complaint_id}:{template_key}:ru")
    kb.adjust(1)
    return kb.as_markup()


def send_template_keyboard(complaint_id):
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Yuborish", callback_data=f"tpl_send:{complaint_id}")
    kb.button(text="✏️ O'zgartirish", callback_data=f"tpl_edit:{complaint_id}")
    kb.button(text="⬅️ Orqaga", callback_data=f"nx:choose:{complaint_id}")
    kb.adjust(1)
    return kb.as_markup()


# =========================
# HELPERS
# =========================

def user_label(message_or_user):
    user = message_or_user.from_user if hasattr(message_or_user, "from_user") else message_or_user
    username = f"@{user.username}" if user.username else "username yo'q"
    return username


def complaint_type_name(value, lang="uz"):
    names = {
        "quality": ("📦 Mahsulot sifati", "📦 Качество товара"),
        "delivery": ("🚚 Yetkazib berish", "🚚 Доставка"),
        "packaging": ("📦 Qadoqlash", "📦 Упаковка"),
        "seller_contact": ("👤 Sotuvchi bilan aloqa", "👤 Связь с продавцом"),
        "other": ("📝 Boshqa masala", "📝 Другой вопрос"),
    }
    uz, ru = names.get(value, (value, value))
    return ru if lang == "ru" else uz


async def send_admin_cashback_request(request_id, message, lang, card_number, card_owner):
    lang_text = "Русский" if lang == "ru" else "O'zbekcha"
    text = (
        "💰 Yangi cashback so'rovi\n\n"
        f"🆔 Ariza ID: {request_id}\n"
        f"👤 Xaridor: {user_label(message)}\n"
        f"🆔 Telegram ID: {message.from_user.id}\n"
        f"🌐 Til: {lang_text}\n\n"
        f"💳 Karta: {card_number}\n"
        f"👤 Karta egasi: {card_owner}\n\n"
        "📌 Cashback shartlari:\n"
        "- Rasmli + 5⭐ ijobiy sharh — 10 000 so'm\n"
        "- Rasmsiz + 5⭐ ijobiy so'zli sharh — 7 000 so'm\n"
        "- Faqat 5⭐ — 5 000 so'm\n\n"
        "Holat: ⏳ Tekshiruvda"
    )
    await bot.send_message(ADMIN_ID, text, reply_markup=cashback_admin_keyboard(request_id))


async def send_admin_complaint(complaint_id, message, lang, data):
    lang_text = "Русский" if lang == "ru" else "O'zbekcha"
    negative = data.get("negative_review", "no")
    negative_text = "Ha" if negative == "yes" else "Yo'q"
    if lang == "ru":
        negative_text = "Да" if negative == "yes" else "Нет"
    type_text = complaint_type_name(data.get("complaint_type", ""), lang)
    text = (
        "📝 Yangi shikoyat\n\n"
        f"🆔 Shikoyat ID: {complaint_id}\n"
        f"👤 Xaridor: {user_label(message)}\n"
        f"🆔 Telegram ID: {message.from_user.id}\n"
        f"🌐 Til: {lang_text}\n\n"
        f"📌 Shikoyat turi: {type_text}\n"
        f"⭐ Salbiy sharh qoldirganmi: {negative_text}\n"
        f"🖼 Salbiy sharh skrinshoti: {data.get('has_negative_screenshot', 'yoq')}\n"
        f"🖼 Muammo rasmi: {data.get('has_problem_image', 'yoq')}\n\n"
        f"💬 Shikoyat matni:\n{data.get('complaint_text', '')}\n\n"
        "Holat: ⏳ Ko'rib chiqilmoqda"
    )
    await bot.send_message(ADMIN_ID, text, reply_markup=complaint_admin_keyboard(complaint_id))


# =========================
# START
# =========================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    add_user(message.from_user)
    await message.answer(
        "🌐 Tilni tanlang / Выберите язык",
        reply_markup=lang_keyboard()
    )


@dp.callback_query(F.data.startswith("lang:"))
async def set_language(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    lang = callback.data.split(":")[1]
    if lang not in ["uz", "ru"]:
        lang = "uz"
    add_user(callback.from_user, lang)
    set_user_language(callback.from_user.id, lang)
    if lang == "ru":
        await callback.message.answer(RU_START_TEXT, reply_markup=main_menu("ru"))
    else:
        await callback.message.answer(UZ_START_TEXT, reply_markup=main_menu("uz"))
    await callback.answer()


@dp.message(F.text.in_(["🌐 Tilni o'zgartirish", "🌐 Изменить язык"]))
async def change_language(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🌐 Tilni tanlang / Выберите язык",
        reply_markup=lang_keyboard()
    )


@dp.message(Command("myid"))
async def myid(message: Message):
    await message.answer(f"Sizning Telegram ID: {message.from_user.id}")


# =========================
# CASHBACK — YANGI TIZIM
# =========================

def money(amount):
    return f"{int(amount):,}".replace(",", " ") + " so'm"


def products_keyboard(lang="uz"):
    kb = InlineKeyboardBuilder()
    for key, product in PRODUCTS.items():
        if not product.get("active",True): continue
        kb.button(text=product[lang], callback_data=f"cash_product:{key}")
    kb.adjust(1)
    return kb.as_markup()


def product_rules_text(product_key, lang):
    product = PRODUCTS[product_key]
    lines = [f"💰 {product[lang]}", ""]
    for review_type, amount in product["options"].items():
        lines.append(f"• {money(amount)} — {REVIEW_LABELS[review_type][lang]}")
    if lang == "ru":
        lines += [
            "", "📌 Отзыв должен быть опубликован.",
            "📸 Отправьте скриншот из раздела «Оставленные отзывы».",
            "📅 Заявку нужно отправить в течение 3 дней после публикации.",
            "⚠️ За один отзыв cashback выплачивается только один раз.",
        ]
    else:
        lines += [
            "", "📌 Sharh publikatsiya qilingan bo'lishi kerak.",
            "📸 «Qoldirilgan sharhlar» bo'limidan skrinshot yuboring.",
            "📅 Ariza publikatsiyadan keyin 3 kun ichida yuborilishi kerak.",
            "⚠️ Har bir sharh uchun cashback faqat bir marta beriladi.",
        ]
    return "\n".join(lines)


def rules_keyboard(product_key, lang):
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Я согласен с условиями" if lang == "ru" else "✅ Shartlarga roziman", callback_data=f"cash_accept:{product_key}")
    kb.button(text="📸 Как сделать скриншот?" if lang == "ru" else "📸 Skrinshotni qanday olish?", callback_data="cash_guide")
    kb.button(text="⬅️ Другой товар" if lang == "ru" else "⬅️ Boshqa mahsulot", callback_data="cash_products")
    kb.adjust(1)
    return kb.as_markup()


def review_type_keyboard(product_key, lang):
    kb = InlineKeyboardBuilder()
    for review_type, amount in PRODUCTS[product_key]["options"].items():
        kb.button(text=f"{REVIEW_LABELS[review_type][lang]} — {money(amount)}", callback_data=f"cash_review:{product_key}:{review_type}")
    kb.adjust(1)
    return kb.as_markup()


def get_cashback_request_new(request_id):
    conn = db(); cur = conn.cursor()
    cur.execute("SELECT * FROM cashback_requests WHERE request_id = ?", (request_id,))
    cols = [c.name for c in cur.description]
    row = cur.fetchone(); conn.close()
    return dict(zip(cols, row)) if row else None


def update_cashback_new(request_id, **fields):
    fields["updated_at"] = now_text()
    sql = ", ".join(f"{k} = ?" for k in fields)
    conn = db(); conn.execute(f"UPDATE cashback_requests SET {sql} WHERE request_id = ?", (*fields.values(), request_id)); conn.commit(); conn.close()


def admin_cashback_caption(item):
    status_map = {"pending": "🟠 Tekshiruvda", "approved": "🟡 To'lov kutilmoqda", "paid": "🟢 Yakunlandi", "rejected": "🔴 Yopildi"}
    review = REVIEW_LABELS.get(item.get("review_type"), {}).get(item.get("language", "uz"), "-")
    extra = ""
    if item.get("status") in ["approved", "paid"]:
        extra += f"\n💵 Tasdiqlangan summa: {money(item.get('amount') or 0)}"
    if item.get("close_reason"):
        extra += f"\n📌 Sabab: {item['close_reason']}"
    username = f"@{item['username']}" if item.get("username") else "username yo'q"
    return (
        f"💰 Cashback arizasi\n\n"
        f"🆔 {item['request_id']}\n"
        f"📦 Mahsulot: {item.get('product_name') or '-'}\n"
        f"📝 Sharh turi: {review}\n"
        f"💰 So'ralgan summa: {money(item.get('requested_amount') or 0)}\n"
        f"👤 Ism: {item.get('full_name') or '-'}\n"
        f"📱 Telegram: {username}\n"
        f"💳 Karta: {item.get('card_number') or '-'}\n"
        f"👤 Karta egasi: {item.get('card_owner') or '-'}\n"
        f"📅 Sana: {item.get('created_at') or '-'}\n"
        f"📍 Holat: {status_map.get(item.get('status'), item.get('status'))}{extra}"
    )


def cashback_admin_keyboard_new(item):
    kb = InlineKeyboardBuilder()
    amounts = sorted(set(PRODUCTS.get(item['product_key'],{}).get('options',{}).values()) | {item.get('requested_amount') or 0}, reverse=True)
    amounts = [a for a in amounts if a>0]
    for amount in amounts:
        kb.button(text=f"✅ {money(amount)}", callback_data=f"cash_approve:{item['request_id']}:{amount}")
    if item.get('review_type') == 'photo_text':
        kb.button(text="📷 Rasmli sharh yo‘q", callback_data=f"cash_close:{item['request_id']}:no_photo")
    kb.button(text="🛍 Do'konga tegishli emas", callback_data=f"cash_close:{item['request_id']}:wrong_shop")
    kb.button(text="⏳ Publikatsiyadan keyin yuboring", callback_data=f"cash_close:{item['request_id']}:not_published")
    kb.button(text="📸 Skrinshot noto'g'ri", callback_data=f"cash_close:{item['request_id']}:bad_screenshot")
    kb.button(text="🔁 Avval cashback olingan", callback_data=f"cash_close:{item['request_id']}:duplicate")
    kb.button(text="📅 3 kunlik muddat o'tgan", callback_data=f"cash_close:{item['request_id']}:expired")
    kb.button(text="✉️ Xabar yozish", callback_data=f"cashback_reply:{item['request_id']}")
    kb.button(text="❌ Rad etish", callback_data=f"cash_close:{item['request_id']}:rejected")
    kb.adjust(1)
    return kb.as_markup()


def cashback_approved_keyboard_new(request_id):
    kb = InlineKeyboardBuilder()
    kb.button(text="💳 To'landi", callback_data=f"cash_paid:{request_id}")
    kb.button(text="✉️ Xabar yozish", callback_data=f"cashback_reply:{request_id}")
    kb.adjust(1)
    return kb.as_markup()


async def edit_admin_cashback_card(item, markup=None):
    try:
        await bot.edit_message_caption(chat_id=item["admin_chat_id"], message_id=item["admin_message_id"], caption=admin_cashback_caption(item), reply_markup=markup)
    except Exception as e:
        logger.error(f"Admin cashback xabarini tahrirlashda xato: {e}")


@dp.message(F.text.in_(["💰 Cashback olish", "💰 Получить cashback"]))
async def cashback_start(message: Message, state: FSMContext):
    await state.clear()
    lang = get_user_language(message.from_user.id)
    if get_daily_cashback_count(message.from_user.id) >= CASHBACK_DAILY_LIMIT:
        await message.answer(f"⚠️ Siz bugun {CASHBACK_DAILY_LIMIT} ta cashback arizasi yubordingiz. Ertaga qayta urinib ko'ring." if lang == "uz" else f"⚠️ Вы сегодня отправили {CASHBACK_DAILY_LIMIT} заявки. Попробуйте завтра.", reply_markup=main_menu(lang))
        return
    await message.answer("Mahsulotni tanlang:" if lang == "uz" else "Выберите товар:", reply_markup=products_keyboard(lang))


@dp.callback_query(F.data == "cash_products")
async def cash_products(callback: CallbackQuery, state: FSMContext):
    await state.clear(); lang = get_user_language(callback.from_user.id)
    await callback.message.edit_text("Mahsulotni tanlang:" if lang == "uz" else "Выберите товар:", reply_markup=products_keyboard(lang)); await callback.answer()


@dp.callback_query(F.data.startswith("cash_product:"))
async def cash_product(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":")[1]; lang = get_user_language(callback.from_user.id)
    if key not in PRODUCTS or not PRODUCTS[key].get('active',True):
        return await callback.answer('Bu mahsulot hozir mavjud emas. Ro‘yxatni yangilang.',show_alert=True)
    await state.update_data(product_key=key)
    await callback.message.edit_text(product_rules_text(key, lang), reply_markup=rules_keyboard(key, lang)); await callback.answer()


@dp.callback_query(F.data == "cash_guide")
async def cash_guide(callback: CallbackQuery):
    lang = get_user_language(callback.from_user.id)
    guide_text = (
        "📸 Как сделать скриншот отзыва?\n\n1️⃣ Откройте приложение Uzum\n2️⃣ Перейдите в Профиль → Мои отзывы\n3️⃣ Дождитесь публикации\n4️⃣ Откройте раздел Оставленные отзывы\n5️⃣ Сделайте скриншот, где видны товар, 5⭐, текст и фото отзыва\n6️⃣ Отправьте его в течение 3 дней"
        if lang == "ru" else
        "📸 Sharh skrinshotini qanday olish kerak?\n\n1️⃣ Uzum ilovasini oching\n2️⃣ Profil → Sharhlarim ga kiring\n3️⃣ Sharh publikatsiya bo'lishini kuting\n4️⃣ Qoldirilgan sharhlar bo'limiga o'ting\n5️⃣ Mahsulot, 5⭐, matn va rasm ko'ringan sahifadan skrinshot oling\n6️⃣ Uni 3 kun ichida yuboring"
    )
    try:
        await bot.send_photo(callback.message.chat.id, GUIDE_PHOTO_1)
        await bot.send_photo(callback.message.chat.id, GUIDE_PHOTO_2, caption=guide_text)
    except Exception:
        await callback.message.answer(guide_text)
    await callback.answer()


@dp.callback_query(F.data.startswith("cash_accept:"))
async def cash_accept(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":")[1]; lang = get_user_language(callback.from_user.id)
    if key not in PRODUCTS or not PRODUCTS[key].get('active',True):
        return await callback.answer('Mahsulot hozir mavjud emas.',show_alert=True)
    await state.update_data(product_key=key)
    await callback.message.edit_text("Sharh turini tanlang:" if lang == "uz" else "Выберите тип отзыва:", reply_markup=review_type_keyboard(key, lang)); await callback.answer()


@dp.callback_query(F.data.startswith("cash_review:"))
async def cash_review(callback: CallbackQuery, state: FSMContext):
    _, key, review_type = callback.data.split(":"); lang = get_user_language(callback.from_user.id)
    if key not in PRODUCTS or not PRODUCTS[key].get('active',True) or review_type not in PRODUCTS[key]['options']:
        return await callback.answer('Tanlov eskirgan. Mahsulotni qayta tanlang.',show_alert=True)
    await state.update_data(product_key=key, review_type=review_type)
    await callback.message.edit_text("📸 Endi «Qoldirilgan sharhlar» bo'limidan skrinshot yuboring." if lang == "uz" else "📸 Теперь отправьте скриншот из раздела «Оставленные отзывы».")
    await state.set_state(CashbackState.waiting_screenshot); await callback.answer()


@dp.message(CashbackState.waiting_screenshot)
async def cashback_screenshot(message: Message, state: FSMContext):
    lang = get_user_language(message.from_user.id)
    if message.photo:
        file_id = message.photo[-1].file_id; unique_id = message.photo[-1].file_unique_id
    elif message.document:
        file_id = message.document.file_id; unique_id = message.document.file_unique_id
    else:
        await message.answer("Iltimos, skrinshotni rasm yoki fayl ko'rinishida yuboring." if lang == "uz" else "Отправьте скриншот как фото или файл."); return
    await state.update_data(screenshot_file_id=file_id, screenshot_unique_id=unique_id)
    await message.answer("2-qadam: Karta raqamingizni yuboring.\nMasalan: 8600 1234 5678 9012" if lang == "uz" else "Шаг 2: Отправьте номер карты.")
    await state.set_state(CashbackState.waiting_card)


@dp.message(CashbackState.waiting_card)
async def cashback_card(message: Message, state: FSMContext):
    lang = get_user_language(message.from_user.id); digits = "".join(ch for ch in (message.text or "") if ch.isdigit())
    if len(digits) != 16:
        await message.answer("Karta raqami 16 ta raqamdan iborat bo'lishi kerak." if lang == "uz" else "Номер карты должен состоять из 16 цифр."); return
    card = " ".join(digits[i:i+4] for i in range(0,16,4)); await state.update_data(card_number=card)
    await message.answer("3-qadam: Karta egasining ism-familiyasini yuboring:" if lang == "uz" else "Шаг 3: Отправьте имя владельца карты:")
    await state.set_state(CashbackState.waiting_card_owner)


@dp.message(CashbackState.waiting_card_owner)
async def cashback_owner(message: Message, state: FSMContext):
    lang = get_user_language(message.from_user.id); data = await state.get_data(); request_id = uuid.uuid4().hex[:10]
    key=data['product_key'];review=data['review_type']
    if key not in PRODUCTS or not PRODUCTS[key].get('active',True) or review not in PRODUCTS[key]['options']:
        await state.clear();return await message.answer('Mahsulot yoki cashback sharti yangilangan. Iltimos, arizani qaytadan boshlang.',reply_markup=main_menu(lang))
    amount=PRODUCTS[key]['options'][review]
    conn=db(); cur=conn.cursor()
    cur.execute("""INSERT INTO cashback_requests (request_id,telegram_id,username,full_name,language,card_number,card_owner,status,amount,created_at,updated_at,product_key,product_name,review_type,requested_amount,screenshot_file_id,screenshot_unique_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (request_id,message.from_user.id,message.from_user.username or "",message.from_user.full_name or "",lang,data["card_number"],message.text.strip(),"pending",0,now_text(),now_text(),key,PRODUCTS[key][lang],review,amount,data["screenshot_file_id"],data["screenshot_unique_id"]))
    conn.commit(); conn.close(); item=get_cashback_request_new(request_id)
    sent=await bot.send_photo(ADMIN_ID,item["screenshot_file_id"],caption=admin_cashback_caption(item),reply_markup=cashback_admin_keyboard_new(item))
    update_cashback_new(request_id,admin_chat_id=sent.chat.id,admin_message_id=sent.message_id)
    await message.answer(render_notice('cash_received',lang,item),reply_markup=main_menu(lang))
    await state.clear()


@dp.callback_query(F.data.startswith("cash_approve:"))
async def cash_approve(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID: await callback.answer("Ruxsat yo'q.",show_alert=True); return
    _,request_id,raw=callback.data.split(":"); amount=int(raw); item=get_cashback_request_new(request_id)
    if not item or item["status"]!="pending": await callback.answer("Ariza allaqachon ko'rib chiqilgan.",show_alert=True); return
    update_cashback_new(request_id,status="approved",amount=amount); item=get_cashback_request_new(request_id)
    await edit_admin_cashback_card(item,cashback_approved_keyboard_new(request_id))
    lang=item['language']
    await bot.send_message(item['telegram_id'],render_notice('approved',lang,item),reply_markup=main_menu(lang))
    await callback.answer("Tasdiqlandi.")


CLOSE_LABELS={"wrong_shop":"Do'konga tegishli emas","not_published":"Sharh publikatsiya qilinmagan","bad_screenshot":"Skrinshot noto'g'ri","duplicate":"Avval cashback olingan","expired":"3 kunlik muddat o'tgan","rejected":"Rad etildi","no_photo":"Rasmli sharh yo‘q"}

@dp.callback_query(F.data.startswith("cash_close:"))
async def cash_close(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID: await callback.answer("Ruxsat yo'q.",show_alert=True); return
    _,request_id,reason=callback.data.split(":"); item=get_cashback_request_new(request_id)
    if not item or item["status"] in ["paid","rejected"]: await callback.answer("Ariza yakunlangan.",show_alert=True); return
    if reason=='rejected':
        await state.update_data(nx_reject_request_id=request_id)
        await state.set_state(TemplateManageState.reject_reason)
        await callback.message.answer('❌ Rad etish sababini O‘ZBEKCHA yozing. Ruscha sababni keyingi bosqichda so‘raymiz. /cancel — bekor qilish')
        await callback.answer();return
    if reason not in CLOSE_LABELS:
        await callback.answer('Noma’lum sabab',show_alert=True);return
    update_cashback_new(request_id,status='rejected',amount=0,close_reason=CLOSE_LABELS[reason])
    item=get_cashback_request_new(request_id)
    await edit_admin_cashback_card(item,None)
    code={'wrong_shop':'wrong','not_published':'unpublished','bad_screenshot':'bad','duplicate':'duplicate','expired':'expired','no_photo':'no_photo'}[reason]
    try:
        await bot.send_message(item['telegram_id'],render_notice(code,item['language'],item),reply_markup=main_menu(item['language']))
    except Exception as e: logger.error('Rad javobini yuborishda xato: %s',e)
    await callback.answer("Ariza yopildi.")


@dp.message(TemplateManageState.reject_reason)
async def newx_reject_with_reason(m:Message,state:FSMContext):
    if m.from_user.id!=ADMIN_ID:return
    if not m.text or not m.text.strip():return await m.answer('Rad etish sababini yozing.')
    d=await state.get_data();req=d.get('nx_reject_request_id')
    item=get_cashback_request_new(req)
    if not item or item['status']!='pending':
        await state.clear();return await m.answer('Ariza topilmadi yoki avval ko‘rib chiqilgan.')
    # Admin yozgan sabab tarjima qilinmaydi; ruscha mijoz uchun ruscha sababni alohida so‘raymiz.
    if item['language']=='ru' and not d.get('nx_reason_uz'):
        await state.update_data(nx_reason_uz=m.text.strip())
        return await m.answer('🇷🇺 Endi RUSCHA sababni yozing:')
    reason=m.text.strip() if item['language']=='ru' else m.text.strip()
    update_cashback_new(req,status='rejected',amount=0,close_reason=d.get('nx_reason_uz',reason))
    item=get_cashback_request_new(req)
    await edit_admin_cashback_card(item,None)
    try:await bot.send_message(item['telegram_id'],render_notice('rejected',item['language'],item,reason),reply_markup=main_menu(item['language']))
    except Exception as e: logger.error('Rad javob xato: %s',e)
    await state.clear();await m.answer('✅ Rad javobi mijoz tilida yuborildi.',reply_markup=admin_main_keyboard())

@dp.callback_query(F.data.startswith("cash_paid:"))
async def cash_paid(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID: await callback.answer("Ruxsat yo'q.",show_alert=True); return
    request_id=callback.data.split(":")[1]; item=get_cashback_request_new(request_id)
    if not item or item["status"]!="approved": await callback.answer("Avval summani tasdiqlang.",show_alert=True); return
    update_cashback_new(request_id,status="paid",paid_at=now_text()); item=get_cashback_request_new(request_id); await edit_admin_cashback_card(item,None)
    lang=item['language']
    await bot.send_message(item['telegram_id'],render_notice('paid',lang,item),reply_markup=cashback_paid_menu(lang))
    await callback.answer("To'landi.")


# Cashback admin xabar yozishi — eski funksiyaning o'zi saqlanadi
@dp.callback_query(F.data.startswith("cashback_reply:"))
async def cashback_reply_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID: await callback.answer("Ruxsat yo'q.", show_alert=True); return
    request_id=callback.data.split(":")[1]; await state.update_data(cashback_reply_request_id=request_id)
    await callback.message.answer("✉️ Cashback so'ragan xaridorga yuboriladigan xabarni yozing:"); await state.set_state(AdminReplyState.waiting_cashback_reply); await callback.answer()


@dp.message(AdminReplyState.waiting_cashback_reply)
async def admin_cashback_reply(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID: return
    data=await state.get_data(); item=get_cashback_request_new(data.get("cashback_reply_request_id"))
    if not item: await message.answer("Cashback arizasi topilmadi."); await state.clear(); return
    await bot.send_message(item["telegram_id"],("✉️ Cashback bo'yicha admin xabari:\n\n" if item["language"]=="uz" else "✉️ Сообщение администратора по cashback:\n\n")+message.text,reply_markup=main_menu(item["language"]))
    await message.answer("✅ Xabar yuborildi."); await state.clear()


# =========================
# CHEK SO'RASH (XARIDOR)
# =========================

@dp.message(F.text.in_(["🧾 Chek so'rash", "🧾 Запросить чек"]))
async def request_check(message: Message):
    lang=get_user_language(message.from_user.id); conn=db(); cur=conn.cursor(); cur.execute("SELECT request_id FROM cashback_requests WHERE telegram_id=? AND status='paid' ORDER BY updated_at DESC LIMIT 1",(message.from_user.id,)); row=cur.fetchone(); conn.close()
    if not row: await message.answer("❌ To'langan cashback arizasi topilmadi." if lang=="uz" else "❌ Оплаченная заявка не найдена.",reply_markup=main_menu(lang)); return
    request_id=row[0]; kb=InlineKeyboardBuilder(); kb.button(text="📸 Chek yuborish",callback_data=f"send_check:{message.from_user.id}:{request_id}")
    await bot.send_message(ADMIN_ID,f"🧾 Xaridor chek so'ramoqda!\n\n👤 {message.from_user.full_name}\n🆔 {message.from_user.id}\n🆔 Ariza: {request_id}",reply_markup=kb.as_markup())
    await message.answer("✅ Chek so'rovingiz adminga yuborildi." if lang=="uz" else "✅ Запрос чека отправлен администратору.",reply_markup=main_menu(lang))


@dp.callback_query(F.data.startswith("send_check:"))
async def send_check_callback(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID: await callback.answer("Ruxsat yo'q.",show_alert=True); return
    _,telegram_id,request_id=callback.data.split(":"); await state.update_data(check_target_telegram_id=int(telegram_id),check_request_id=request_id)
    await callback.message.answer("📸 Chek rasmini yuboring:"); await state.set_state(AdminReplyState.waiting_check_photo); await callback.answer()


@dp.message(AdminReplyState.waiting_check_photo)
async def admin_check_photo(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID: return
    if not message.photo and not message.document: await message.answer("Chek rasmini yuboring."); return
    data=await state.get_data(); target=data.get("check_target_telegram_id")
    if not target: await message.answer("Ma'lumot topilmadi."); await state.clear(); return
    lang=get_user_language(target); await bot.send_message(target,"🧾 So'ragan chekingiz:" if lang=="uz" else "🧾 Запрошенный чек:",reply_markup=main_menu(lang))
    if message.photo: await bot.send_photo(target,message.photo[-1].file_id)
    else: await bot.send_document(target,message.document.file_id)
    await message.answer("✅ Chek xaridorga yuborildi."); await state.clear()


# =========================
# COMPLAINTS
# =========================

@dp.message(F.text.in_(["📝 Shikoyat qoldirish", "📝 Оставить жалобу"]))
async def complaint_start(message: Message, state: FSMContext):
    await state.clear()
    lang = get_user_language(message.from_user.id)
    await message.answer(
        "📝 Shikoyat qoldirish\n\nIltimos, murojaat turini tanlang:"
        if lang == "uz"
        else "📝 Оставить жалобу\n\nПожалуйста, выберите тип обращения:",
        reply_markup=complaint_type_keyboard(lang)
    )


@dp.callback_query(F.data.startswith("complaint_type:"))
async def complaint_type_selected(callback: CallbackQuery, state: FSMContext):
    lang = get_user_language(callback.from_user.id)
    complaint_type = callback.data.split(":")[1]

    if complaint_type == "delivery":
        await callback.message.answer(
            RU_DELIVERY_TEXT if lang == "ru" else UZ_DELIVERY_TEXT,
            reply_markup=main_menu(lang)
        )
        await callback.answer()
        return

    await state.update_data(
        complaint_type=complaint_type,
        complaint_type_name=complaint_type_name(complaint_type, lang)
    )

    await callback.message.answer(
        "Siz ushbu muammo bo'yicha Uzum'da salbiy sharh qoldirganmisiz?"
        if lang == "uz"
        else "Вы уже оставляли негативный отзыв по этой проблеме в Uzum?",
        reply_markup=negative_review_keyboard(lang)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("negative_review:"))
async def negative_review_selected(callback: CallbackQuery, state: FSMContext):
    lang = get_user_language(callback.from_user.id)
    answer = callback.data.split(":")[1]
    await state.update_data(negative_review=answer)

    if answer == "yes":
        await callback.message.answer(
            "Iltimos, Uzum'da qoldirgan salbiy sharhingiz skrinshotini yuboring."
            if lang == "uz"
            else "Пожалуйста, отправьте скриншот негативного отзыва, который вы оставили в Uzum."
        )
        await state.set_state(ComplaintState.waiting_negative_screenshot)
    else:
        await callback.message.answer(RU_COMPLAINT_PRE_TEXT if lang == "ru" else UZ_COMPLAINT_PRE_TEXT)
        await state.set_state(ComplaintState.waiting_text)

    await callback.answer()


@dp.message(ComplaintState.waiting_negative_screenshot)
async def negative_screenshot(message: Message, state: FSMContext):
    lang = get_user_language(message.from_user.id)
    if not message.photo and not message.document:
        await message.answer(
            "Iltimos, salbiy sharh skrinshotini rasm yoki fayl ko'rinishida yuboring."
            if lang == "uz"
            else "Пожалуйста, отправьте скриншот негативного отзыва в виде фото или файла."
        )
        return
    await state.update_data(
        negative_screenshot_message_id=message.message_id,
        has_negative_screenshot="bor"
    )
    await message.answer(RU_COMPLAINT_PRE_TEXT if lang == "ru" else UZ_COMPLAINT_PRE_TEXT)
    await state.set_state(ComplaintState.waiting_text)


@dp.message(ComplaintState.waiting_text)
async def complaint_text(message: Message, state: FSMContext):
    lang = get_user_language(message.from_user.id)
    await state.update_data(complaint_text=message.text.strip())
    await message.answer(
        "Agar muammoga oid rasm yoki skrinshot bo'lsa, yuboring.\n\nAgar rasm yo'q bo'lsa, '⏭ O'tkazib yuborish' tugmasini bosing."
        if lang == "uz"
        else "Если есть фото или скриншот по проблеме, отправьте его.\n\nЕсли фото нет, нажмите '⏭ Пропустить'.",
        reply_markup=skip_keyboard(lang)
    )
    await state.set_state(ComplaintState.waiting_problem_image)


@dp.message(ComplaintState.waiting_problem_image)
async def complaint_problem_image(message: Message, state: FSMContext):
    lang = get_user_language(message.from_user.id)

    skip_text = "⏭ O'tkazib yuborish" if lang == "uz" else "⏭ Пропустить"
    has_problem_image = "yoq"
    problem_image_message_id = None

    if message.text == skip_text:
        has_problem_image = "yoq"
    elif message.photo or message.document:
        has_problem_image = "bor"
        problem_image_message_id = message.message_id
    else:
        await message.answer(
            "Rasm/skrinshot yuboring yoki '⏭ O'tkazib yuborish' tugmasini bosing."
            if lang == "uz"
            else "Отправьте фото/скриншот или нажмите '⏭ Пропустить'."
        )
        return

    await state.update_data(
        has_problem_image=has_problem_image,
        problem_image_message_id=problem_image_message_id
    )

    final_data = await state.get_data()
    complaint_id = uuid.uuid4().hex[:8]

    save_complaint(complaint_id, message, lang, final_data)

    await message.answer(render_notice('received',lang,{'complaint_id':complaint_id}),reply_markup=main_menu(lang))

    if ADMIN_ID:
        try:
            await send_admin_complaint(complaint_id, message, lang, final_data)
            negative_message_id = final_data.get("negative_screenshot_message_id")
            if negative_message_id:
                await bot.forward_message(ADMIN_ID, message.chat.id, negative_message_id)
            if problem_image_message_id:
                await bot.forward_message(ADMIN_ID, message.chat.id, problem_image_message_id)
        except Exception as e:
            logger.error(f"Admin ga shikoyat yuborishda xato: {e}")

    await state.clear()


# =========================
# ADMIN COMPLAINT ACTIONS
# =========================

@dp.callback_query(F.data.startswith("complaint_reply:"))
async def complaint_reply(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    complaint_id = callback.data.split(":")[1]
    item = get_complaint(complaint_id)

    if not item:
        await callback.answer("Shikoyat topilmadi.", show_alert=True)
        return

    await state.update_data(complaint_id=complaint_id)
    await callback.message.answer("✉️ Xaridorga yuboriladigan javobni yozing:")
    await state.set_state(AdminReplyState.waiting_custom_reply)
    await callback.answer()


@dp.message(AdminReplyState.waiting_custom_reply)
async def admin_custom_reply(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return

    data = await state.get_data()
    complaint_id = data.get("complaint_id")
    item = get_complaint(complaint_id)

    if not item:
        await message.answer("Shikoyat topilmadi.")
        await state.clear()
        return

    reply_text = message.text.strip()
    lang = item["language"]

    try:
        await bot.send_message(
            item["telegram_id"],
            (
                "✉️ Shikoyatingiz bo'yicha admin javobi:\n\n"
                f"{reply_text}"
            ) if lang == "uz" else (
                "✉️ Ответ администратора по вашей жалобе:\n\n"
                f"{reply_text}"
            ),
            reply_markup=main_menu(lang)
        )
    except Exception as e:
        logger.error(f"Admin javobini yuborishda xato: {e}")

    update_complaint_status(complaint_id, "answered", reply_text)
    await message.answer("✅ Javob xaridorga yuborildi.")
    await state.clear()


@dp.callback_query(F.data.startswith("complaint_done:"))
async def complaint_done(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    complaint_id = callback.data.split(":")[1]
    item = get_complaint(complaint_id)

    if not item:
        await callback.answer("Shikoyat topilmadi.", show_alert=True)
        return

    lang = item["language"]

    try:
        await bot.send_message(item['telegram_id'],render_notice('resolved',lang,item),reply_markup=main_menu(lang))
    except Exception as e: logger.error('Complaint done xato: %s',e)

    update_complaint_status(complaint_id, "done")
    await callback.message.answer("✅ Shikoyat ko'rib chiqildi deb belgilandi.")
    await callback.answer()


@dp.callback_query(F.data.startswith("complaint_reject:"))
async def complaint_reject(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    complaint_id = callback.data.split(":")[1]
    item = get_complaint(complaint_id)

    if not item:
        await callback.answer("Shikoyat topilmadi.", show_alert=True)
        return

    lang = item["language"]

    try:
        await bot.send_message(item['telegram_id'],render_notice('complaint_rejected',lang,item),reply_markup=main_menu(lang))
    except Exception as e: logger.error('Complaint rejected xato: %s',e)

    update_complaint_status(complaint_id, "rejected")
    await callback.message.answer("❌ Shikoyat rad etildi.")
    await callback.answer()


# =========================
# ADMIN TEMPLATES
# =========================

@dp.callback_query(F.data.startswith("complaint_templates:"))
async def complaint_templates(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    complaint_id = callback.data.split(":")[1]
    item = get_complaint(complaint_id)

    if not item:
        await callback.answer("Shikoyat topilmadi.", show_alert=True)
        return

    await callback.message.answer(
        "📋 Shablon javobni tanlang:",
        reply_markup=template_list_keyboard(complaint_id)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("tpl_choose:"))
async def template_choose(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    _, complaint_id, template_key = callback.data.split(":")
    item = get_complaint(complaint_id)

    if not item:
        await callback.answer("Shikoyat topilmadi.", show_alert=True)
        return

    preferred_lang = item["language"]

    lang_label = "🇷🇺 Русский" if preferred_lang == "ru" else "🇺🇿 O'zbekcha"
    await callback.message.answer(
        "Xaridor tili: " + lang_label + "\n\nQaysi tilda yuboramiz?",
        reply_markup=template_lang_keyboard(complaint_id, template_key, preferred_lang)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("tpl_lang:"))
async def template_lang(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    _, complaint_id, template_key, lang = callback.data.split(":")
    item = get_complaint(complaint_id)

    if not item:
        await callback.answer("Shikoyat topilmadi.", show_alert=True)
        return

    text = ADMIN_TEMPLATES[template_key][lang]
    pending_admin_replies[complaint_id] = {"text": text, "lang": lang}

    await callback.message.answer(
        f"Shu javobni yuboramizmi?\n\n{text}",
        reply_markup=send_template_keyboard(complaint_id)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("tpl_send:"))
async def template_send(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    complaint_id = callback.data.split(":")[1]
    item = get_complaint(complaint_id)
    reply = pending_admin_replies.pop(complaint_id, None)

    if not item or not reply:
        await callback.answer("Ma'lumot topilmadi.", show_alert=True)
        return

    user_lang = item["language"]
    text = reply["text"]

    try:
        await bot.send_message(
            item["telegram_id"],
            (
                "✉️ Shikoyatingiz bo'yicha admin javobi:\n\n"
                f"{text}"
            ) if user_lang == "uz" else (
                "✉️ Ответ администратора по вашей жалобе:\n\n"
                f"{text}"
            ),
            reply_markup=main_menu(user_lang)
        )
    except Exception as e:
        logger.error(f"Shablon javobni yuborishda xato: {e}")

    update_complaint_status(complaint_id, "answered", text)
    await callback.message.answer("✅ Shablon javob xaridorga yuborildi.")
    await callback.answer()


@dp.callback_query(F.data.startswith("tpl_edit:"))
async def template_edit(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    complaint_id = callback.data.split(":")[1]

    if complaint_id not in pending_admin_replies:
        await callback.answer("Shablon topilmadi.", show_alert=True)
        return

    await state.update_data(complaint_id=complaint_id)
    await callback.message.answer("✏️ Tahrirlangan javob matnini yuboring:")
    await state.set_state(AdminReplyState.waiting_template_edit)
    await callback.answer()


@dp.message(AdminReplyState.waiting_template_edit)
async def template_edit_text(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return

    data = await state.get_data()
    complaint_id = data.get("complaint_id")

    if complaint_id not in pending_admin_replies:
        await message.answer("Shablon topilmadi.")
        await state.clear()
        return

    pending_admin_replies[complaint_id]["text"] = message.text.strip()

    await message.answer(
        f"Shu javobni yuboramizmi?\n\n{message.text.strip()}",
        reply_markup=send_template_keyboard(complaint_id)
    )
    await state.clear()


# =========================
# ADMIN PANEL
# =========================

@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("Siz admin emassiz.")
        return

    stats = get_report_stats()
    await message.answer("⚙️ NEWX admin paneli",reply_markup=admin_main_keyboard())
    await message.answer(format_report(stats))


@dp.message(Command("hisobot"))
async def hisobot_command(message: Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("Siz admin emassiz.")
        return

    stats = get_report_stats()
    await message.answer(format_report(stats))




@dp.message(Command("getid"))
async def getid_command(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    await message.answer("📎 Rasmni yuboring — file_id olasiz:")


@dp.message(F.photo & (F.from_user.id == ADMIN_ID))
async def admin_photo_file_id(message: Message, state: FSMContext):
    current_state = await state.get_state()
    # Faqat hech qanday state yo'q bo'lganda file_id yuborsin
    if current_state is not None:
        return
    file_id = message.photo[-1].file_id
    await message.answer(f"📎 File ID:\n<code>{file_id}</code>", parse_mode="HTML")

# =========================
# ERKIN XABAR
# =========================

@dp.message(F.text & ~F.text.startswith("/"))
async def free_message(message: Message, state: FSMContext):
    if message.from_user.id == ADMIN_ID:
        return

    # Cashback yoki shikoyat jarayoni davom etayotgan bo'lsa,
    # tegishli state handlerlari xabarni o'zi qabul qiladi.
    current_state = await state.get_state()
    if current_state is not None:
        return

    lang = get_user_language(message.from_user.id)
    await message.answer(
        "Murojaat yuborish uchun menyudan «Cashback olish» yoki «Shikoyat qoldirish» bo'limini tanlang."
        if lang == "uz"
        else "Чтобы отправить обращение, выберите в меню «Получить cashback» или «Оставить жалобу».",
        reply_markup=main_menu(lang)
    )


@dp.callback_query(F.data.startswith("free_reply:"))
async def free_reply_callback(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q.", show_alert=True)
        return

    target_id = int(callback.data.split(":")[1])
    await state.update_data(free_reply_target_id=target_id)
    await callback.message.answer("✉️ Xaridorga yuboriladigan javobni yozing:")
    await state.set_state(AdminReplyState.waiting_free_reply)
    await callback.answer()


@dp.message(AdminReplyState.waiting_free_reply)
async def admin_free_reply(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return

    data = await state.get_data()
    target_id = data.get("free_reply_target_id")

    if not target_id:
        await message.answer("Xaridor topilmadi.")
        await state.clear()
        return

    lang = get_user_language(target_id)

    try:
        await bot.send_message(
            target_id,
            f"✉️ Admin javobi:\n\n{message.text.strip()}",
            reply_markup=main_menu(lang)
        )
        await message.answer("✅ Javob xaridorga yuborildi.")
    except Exception as e:
        logger.error(f"Erkin javob yuborishda xato: {e}")
        await message.answer("❌ Xabarni yuborishda xato.")

    await state.clear()

# =========================
# AVTOMATIK KUNLIK HISOBOT
# =========================

async def send_daily_report():
    if not ADMIN_ID or not is_daily_report_enabled():
        return
    try:
        stats = get_report_stats()
        report_text = "🕗 Kunlik avtomatik hisobot\n\n" + format_report(stats)
        await bot.send_message(ADMIN_ID, report_text)
        logger.info("Kunlik hisobot yuborildi.")
    except Exception as e:
        logger.error(f"Kunlik hisobotni yuborishda xato: {e}")


# =========================
# RUN
# =========================

async def main():
    _db_pool.open()
    _db_pool.wait(timeout=30)
    init_db()
    init_newx_extensions()
    init_report_settings()

    scheduler = AsyncIOScheduler(timezone="Asia/Tashkent")
    scheduler.add_job(send_daily_report, "cron", hour=20, minute=0)
    scheduler.add_job(newx_monthly_paid_report, "cron", day=1, hour=9, minute=0)
    scheduler.start()

    logger.info("Uzum Cashback Bot ishga tushdi...")
    try:
        await dp.start_polling(bot)
    finally:
        _db_pool.close()


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
