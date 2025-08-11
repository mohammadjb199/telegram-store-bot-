"""
telegram_store_bot - نسخهٔ پایه (Python + aiogram)

شامل:
- bot.py: کد اصلی ربات
- راهنمای سریع در بالای همین فایل (README)

نیازمندی‌ها:
- Python 3.10+
- بسته‌ها: aiogram, aiosqlite, python-dotenv

نصب:
1) virtualenv فعال کن
   python -m venv venv
   source venv/bin/activate   # لینوکس/مک
   venv\Scripts\activate    # ویندوز
2) نصب وابستگی‌ها
   pip install -r requirements.txt

راه‌اندازی:
- فایل .env را بساز و مقدار TG_BOT_TOKEN را قرار بده.
- اجرا:
   python bot.py

پیش‌فرض‌ها این پروژه:
- polling برای اجرا
- پرداخت شبیه‌سازی شده (می‌تونی درگاه واقعی اضافه کنی)
- دیتابیس sqlite به نام store.db
- ساده و قابل توسعه
"""

import os
import asyncio
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
import aiosqlite
from dotenv import load_dotenv

load_dotenv()
API_TOKEN = os.getenv("TG_BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID") or 0)  # شناسهٔ ادمین (اختیاری)

if not API_TOKEN:
    raise RuntimeError("لطفاً توکن ربات را در متغیر محیطی TG_BOT_TOKEN قرار دهید.")

bot = Bot(token=API_TOKEN)
dp = Dispatcher()
DB_PATH = "store.db"

# کاتالوگ نمونه — در عمل این را در DB قرار دهید یا از فایل JSON/CSV بارگذاری کنید
CATALOG = {
    1: {"title": "محصول A", "price": 25000, "desc": "توضیح محصول A"},
    2: {"title": "محصول B", "price": 45000, "desc": "توضیح محصول B"},
    3: {"title": "محصول C", "price": 120000, "desc": "توضیح محصول C"},
}

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS carts(
            user_id INTEGER,
            product_id INTEGER,
            qty INTEGER,
            PRIMARY KEY(user_id, product_id)
        )
        """)
        await db.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            total INTEGER,
            status TEXT,
            created_at TEXT
        )
        """)
        await db.commit()

# Helpers
async def add_to_cart_db(user_id: int, product_id: int, qty: int = 1):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT qty FROM carts WHERE user_id=? AND product_id=?", (user_id, product_id))
        row = await cur.fetchone()
        if row:
            new_qty = row[0] + qty
            await db.execute("UPDATE carts SET qty=? WHERE user_id=? AND product_id=?", (new_qty, user_id, product_id))
        else:
            await db.execute("INSERT INTO carts(user_id, product_id, qty) VALUES(?,?,?)", (user_id, product_id, qty))
        await db.commit()

async def get_cart_db(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT product_id, qty FROM carts WHERE user_id=?", (user_id,))
        rows = await cur.fetchall()
    return rows

async def clear_cart_db(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM carts WHERE user_id=?", (user_id,))
        await db.commit()

async def create_order_db(user_id: int, total: int):
    import datetime
    now = datetime.datetime.utcnow().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("INSERT INTO orders(user_id, total, status, created_at) VALUES(?,?,?,?)", (user_id, total, 'pending', now))
        await db.commit()
        return cur.lastrowid

# Handlers
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="مشاهدهٔ محصولات", callback_data="show_catalog")],
        [InlineKeyboardButton(text="سبد خرید", callback_data="view_cart")]
    ])
    await message.answer(f"سلام {message.from_user.first_name or ''}! خوش اومدی به فروشگاه کوچک ما.", reply_markup=kb)

@dp.callback_query(lambda c: c.data == "show_catalog")
async def show_catalog(cb: types.CallbackQuery):
    # ارسال هر محصول با دکمهٔ افزودن
    for pid, info in CATALOG.items():
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="افزودن به سبد", callback_data=f"add_{pid}")],
        ])
        text = f"{info['title']}\nقیمت: {info['price']:,} تومان\n{info.get('desc','') }"
        await cb.message.reply(text, reply_markup=kb)
    await cb.answer()

@dp.callback_query(lambda c: c.data and c.data.startswith("add_"))
async def add_to_cart(cb: types.CallbackQuery):
    pid = int(cb.data.split("_")[1])
    uid = cb.from_user.id
    if pid not in CATALOG:
        await cb.answer("محصول پیدا نشد.", show_alert=True)
        return
    await add_to_cart_db(uid, pid, 1)
    await cb.answer("به سبد اضافه شد ✅")

@dp.callback_query(lambda c: c.data == "view_cart")
async def view_cart(cb: types.CallbackQuery):
    uid = cb.from_user.id
    rows = await get_cart_db(uid)
    if not rows:
        await cb.message.answer("سبد خرید شما خالی است.")
        await cb.answer()
        return
    text = "سبد شما:\n"
    total = 0
    for pid, qty in rows:
        p = CATALOG.get(pid)
        if not p: continue
        line = f"{p['title']} x{qty} — {p['price']*qty:,} تومان\n"
        total += p['price']*qty
        text += line
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="پرداخت (شبیه‌سازی)", callback_data="checkout")],
        [InlineKeyboardButton(text="پاک کردن سبد", callback_data="clear_cart")]
    ])
    text += f"\nجمع: {total:,} تومان"
    await cb.message.answer(text, reply_markup=kb)
    await cb.answer()

@dp.callback_query(lambda c: c.data == "clear_cart")
async def clear_cart(cb: types.CallbackQuery):
    uid = cb.from_user.id
    await clear_cart_db(uid)
    await cb.answer("سبد پاک شد ✅")
    await cb.message.answer("سبد خرید شما پاک شد.")

@dp.callback_query(lambda c: c.data == "checkout")
async def checkout(cb: types.CallbackQuery):
    uid = cb.from_user.id
    rows = await get_cart_db(uid)
    if not rows:
        await cb.answer("سبد خالی است.")
        return
    total = 0
    for pid, qty in rows:
        p = CATALOG.get(pid)
        if p:
            total += p['price'] * qty
    # پرداخت شبیه‌سازی شده — در اینجا می‌تونی کد اتصال به درگاه رو بگذاری
    order_id = await create_order_db(uid, total)
    await clear_cart_db(uid)
    await cb.message.answer(f"پرداخت شبیه‌سازی شد. سفارش شما ثبت شد. شماره سفارش: #{order_id}")
    await cb.answer()
    # خبر به ادمین
    if ADMIN_ID:
        await bot.send_message(ADMIN_ID, f"سفارش جدید: #{order_id} — کاربر: {uid} — جمع: {total:,} تومان")

# Admin: view orders (simple)
@dp.message(Command("orders"))
async def admin_orders(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.reply("شما ادمین نیستید.")
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id, user_id, total, status, created_at FROM orders ORDER BY id DESC LIMIT 50")
        rows = await cur.fetchall()
    if not rows:
        await message.reply("سفارشی وجود ندارد.")
        return
    text = "آخرین سفارش‌ها:\n"
    for r in rows:
        text += f"#{r[0]} — user:{r[1]} — {r[2]:,} تومان — {r[3]} — {r[4]}\n"
    await message.reply(text)

async def main():
    await init_db()
    print("Bot is starting (polling)...")
    await dp.start_polling(bot)

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("Shutting down")
