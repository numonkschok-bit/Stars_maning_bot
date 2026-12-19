import asyncio
import logging
import os
import sqlite3
import time

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, LabeledPrice, Message, PreCheckoutQuery, ReplyKeyboardMarkup,
)
from aiohttp import web
from dotenv import load_dotenv
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_ID", "123456789").split(",") if x.strip().isdigit()}
CHECK_CHANNEL_ID = int(os.getenv("CHEK_CHANNEL_ID", "-100123456789"))

conn = sqlite3.connect("stars_miner.db", check_same_thread=False)
cursor = conn.cursor()

def init_db():
    cursor.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, vip INTEGER DEFAULT 0, balance REAL DEFAULT 0.0,
        last_bonus INTEGER DEFAULT 0, last_mine INTEGER DEFAULT 0,
        referrer_id INTEGER, referrals_count INTEGER DEFAULT 0, banned INTEGER DEFAULT 0)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS vip_tiers (
        level INTEGER PRIMARY KEY, name TEXT, price_stars INTEGER, daily_mine REAL, daily_bonus REAL)""")
    defaults = [
        (0, "Oddiy (Free)", 0, 0.7, 0.2), (1, "VIP 1 — Boshlang'ich", 10, 1.5, 0.4),
        (2, "VIP 2 — Bronza", 20, 2.5, 0.7), (3, "VIP 3 — Kumush", 35, 4.0, 1.1),
        (4, "VIP 4 — Oltin", 55, 6.0, 1.6), (5, "VIP 5 — Platina", 80, 9.0, 2.2),
        (6, "VIP 6 — Olmos", 115, 13.0, 3.0), (7, "VIP 7 — Yoqut", 160, 18.0, 4.0),
        (8, "VIP 8 — Imperator", 220, 25.0, 5.5), (9, "VIP 9 — Afsona", 300, 35.0, 7.5),
        (10, "VIP 10 — Qirol", 450, 50.0, 10.0),
    ]
    cursor.executemany("INSERT OR IGNORE INTO vip_tiers VALUES (?,?,?,?,?)", defaults)
    # VAZIFA - endi link + kanal bor!
    cursor.execute("""CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, link TEXT, channel_username TEXT, channel_id TEXT, reward REAL)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS user_tasks (user_id INTEGER, task_id INTEGER, PRIMARY KEY (user_id, task_id))""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS withdraws (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount REAL, method TEXT, details TEXT, status TEXT)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)""")
    cursor.execute("INSERT OR IGNORE INTO settings VALUES ('min_withdraw', '15.0')")
    # MAJBURIY OBUNA
    cursor.execute("""CREATE TABLE IF NOT EXISTS forced_channels (
        id INTEGER PRIMARY KEY AUTOINCREMENT, channel_id TEXT, username TEXT, title TEXT)""")
    conn.commit()
init_db()

class WithdrawStates(StatesGroup):
    waiting_amount = State()
    waiting_post_link2 = State()

class AdminStates(StatesGroup):
    add_task_title = State()
    add_task_link = State()
    add_task_channel = State()
    add_task_reward = State()
    edit_vip_level = State()
    edit_vip_price = State()
    edit_min_wd = State()
    give_balance_id = State()
    give_balance_amount = State()
    ban_id = State()
    broadcast_text = State()
    del_task_id = State()
    edit_bonus_level = State()
    edit_bonus_amount = State()
    edit_mine_level = State()
    edit_mine_amount = State()
    force_add_username = State()
    force_del_id = State()

def get_vip_tiers():
    cursor.execute("SELECT level, name, price_stars, daily_mine, daily_bonus FROM vip_tiers ORDER BY level")
    return {r[0]: {"name": r[1], "price": r[2], "mine_rate": r[3], "bonus_rate": r[4]} for r in cursor.fetchall()}

def ensure_user(user_id, ref_id=None):
    cursor.execute("SELECT user_id FROM users WHERE user_id=?", (user_id,))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO users (user_id, last_mine, referrer_id) VALUES (?, ?, ?)", (user_id, int(time.time()), ref_id))
        if ref_id and ref_id != user_id:
            cursor.execute("UPDATE users SET referrals_count=referrals_count+1, balance=balance+1.0 WHERE user_id=?", (ref_id,))
        conn.commit()

def update_mining(user_id: int):
    now = int(time.time())
    cursor.execute("SELECT vip, balance, last_mine FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if not row: return
    vip, balance, last_mine = row
    if last_mine == 0:
        cursor.execute("UPDATE users SET last_mine=? WHERE user_id=?", (now, user_id)); conn.commit(); return
    tiers = get_vip_tiers()
    rate = tiers.get(vip, tiers[0])["mine_rate"] / 86400
    earned = max(0, now - last_mine) * rate
    cursor.execute("UPDATE users SET balance=?, last_mine=? WHERE user_id=?", (balance+earned, now, user_id)); conn.commit()

def is_banned(user_id):
    cursor.execute("SELECT banned FROM users WHERE user_id=?", (user_id,))
    r = cursor.fetchone()
    return r and r[0]==1

def main_menu(is_admin=False):
    rows = [[KeyboardButton(text="Balans"), KeyboardButton(text="Bonus")],
            [KeyboardButton(text="Zadaniya"), KeyboardButton(text="Referal")],
            [KeyboardButton(text="VIP sotib olish"), KeyboardButton(text="Withdraw")]]
    if is_admin: rows.append([KeyboardButton(text="Admin panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
router = Router()
dp.include_router(router)

# --- MAJBURIY OBUNA TEKSHIRISH ---
async def check_forced(user_id):
    cursor.execute("SELECT channel_id, username, title FROM forced_channels")
    rows = cursor.fetchall()
    if not rows: return True, None
    kb_rows = []
    for ch_id, username, title in rows:
        try:
            m = await bot.get_chat_member(int(ch_id), user_id)
            if m.status not in ["member", "administrator", "creator"]:
                kb_rows.append([InlineKeyboardButton(text=f"📢 {title}", url=f"https://t.me/{username.replace('@','')}")])
        except:
            kb_rows.append([InlineKeyboardButton(text=f"📢 {title}", url=f"https://t.me/{username.replace('@','')}")])
    if kb_rows:
        kb_rows.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data="check_sub")])
        return False, InlineKeyboardMarkup(inline_keyboard=kb_rows)
    return True, None

@router.callback_query(F.data=="check_sub")
async def check_sub_cb(call: CallbackQuery):
    ok, kb = await check_forced(call.from_user.id)
    if ok:
        await call.message.edit_text("✅ Obuna tasdiqlandi! /start ni bosing.")
    else:
        await call.answer("❌ Hali obuna bo'lmadingiz!", show_alert=True)

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    args = message.text.split()
    ref_id = None
    if len(args)>1 and args[1].startswith("ref_"):
        try: ref_id = int(args[1].split("_")[1])
        except: pass
    user_id = message.from_user.id
    if is_banned(user_id):
        await message.answer("⛔ Siz bloklangansiz."); return
    ensure_user(user_id, ref_id)
    # MAJBURIY OBUNA
    ok, kb = await check_forced(user_id)
    if not ok:
        await message.answer("⛔ Avval kanallarga obuna bo'ling!", reply_markup=kb)
        return
    update_mining(user_id)
    tiers = get_vip_tiers()
    cursor.execute("SELECT vip, balance FROM users WHERE user_id=?", (user_id,))
    vip, balance = cursor.fetchone()
    await message.answer(f"<b>Xush kelibsiz, {message.from_user.full_name}!</b>\n\n👑 Daraja: <b>{tiers[vip]['name']}</b>\n💰 Balans: <b>{balance:.2f} ★</b>\n⛏ Tezlik: <b>{tiers[vip]['mine_rate']} ★/kun</b>",
        parse_mode="HTML", reply_markup=main_menu(user_id in ADMIN_IDS))

@router.message(F.text=="Balans")
async def show_balance(message: Message):
    ensure_user(message.from_user.id); update_mining(message.from_user.id)
    cursor.execute("SELECT vip, balance, referrals_count FROM users WHERE user_id=?", (message.from_user.id,))
    vip, bal, ref_cnt = cursor.fetchone()
    tiers = get_vip_tiers()
    await message.answer(f"💰 <b>Balans:</b>\n\n🆔 ID: <code>{message.from_user.id}</code>\n👑 Daraja: <b>{tiers[vip]['name']}</b>\n⭐ Balans: <b>{bal:.2f} ★</b>\n🚀 Tezlik: <b>{tiers[vip]['mine_rate']} ★/kun</b>\n👥 Takliflar: <b>{ref_cnt}</b>", parse_mode="HTML")

@router.message(F.text=="Bonus")
async def claim_bonus(message: Message):
    ok, kb = await check_forced(message.from_user.id)
    if not ok:
        await message.answer("⛔ Avval obuna bo'ling!", reply_markup=kb); return
    ensure_user(message.from_user.id); update_mining(message.from_user.id)
    user_id=message.from_user.id; now=int(time.time())
    cursor.execute("SELECT last_bonus, vip FROM users WHERE user_id=?", (user_id,))
    last_bonus, vip = cursor.fetchone()
    if now-last_bonus < 86400:
        left=86400-(now-last_bonus); h,rem=divmod(left,3600); m=rem//60
        await message.answer(f"⏳ Bonus hali tayyor emas. Qolgan: <b>{h} soat {m} daqiqa</b>", parse_mode="HTML"); return
    bonus=get_vip_tiers()[vip]["bonus_rate"]
    cursor.execute("UPDATE users SET balance=balance+?, last_bonus=? WHERE user_id=?", (bonus, now, user_id)); conn.commit()
    await message.answer(f"🎁 Siz <b>{bonus} ★</b> bonus oldingiz.", parse_mode="HTML")

# --- VAZIFALAR - TEKSHIRISH BILAN ---
@router.message(F.text=="Zadaniya")
async def tasks_menu(message: Message):
    ensure_user(message.from_user.id)
    cursor.execute("SELECT id, title, reward FROM tasks"); tasks=cursor.fetchall()
    cursor.execute("SELECT task_id FROM user_tasks WHERE user_id=?", (message.from_user.id,)); done={r[0] for r in cursor.fetchall()}
    if not tasks: await message.answer("📋 Hozircha vazifa yo'q."); return
    kb=[[InlineKeyboardButton(text=f"{'✅ ' if tid in done else ''}{title} (+{reward}★)", callback_data=f"do_task_{tid}")] for tid,title,reward in tasks]
    await message.answer("📋 <b>Vazifalar:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode="HTML")

@router.callback_query(F.data.startswith("do_task_"))
async def process_task(call: CallbackQuery):
    task_id=int(call.data.split("_")[2]); user_id=call.from_user.id; ensure_user(user_id)
    cursor.execute("SELECT task_id FROM user_tasks WHERE user_id=? AND task_id=?", (user_id,task_id))
    if cursor.fetchone(): await call.answer("Allaqachon bajarilgan!", show_alert=True); return
    cursor.execute("SELECT title, link, channel_username, reward FROM tasks WHERE id=?", (task_id,)); row=cursor.fetchone()
    if not row: await call.answer("Topilmadi", show_alert=True); return
    title, link, ch_user, reward = row
    # Kanalga obuna bo'lganmi - tekshirish
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Kanalga o'tish", url=link)],
        [InlineKeyboardButton(text="✅ Tekshirish", callback_data=f"check_task_{task_id}")]
    ])
    await call.message.answer(f"📋 <b>{title}</b>\n\n1. Kanalga obuna bo'ling\n2. ✅ Tekshirish ni bosing\n\nMukofot: <b>{reward} ★</b>", reply_markup=kb, parse_mode="HTML")
    await call.answer()

@router.callback_query(F.data.startswith("check_task_"))
async def check_task(call: CallbackQuery):
    task_id=int(call.data.split("_")[2]); user_id=call.from_user.id
    cursor.execute("SELECT task_id FROM user_tasks WHERE user_id=? AND task_id=?", (user_id,task_id))
    if cursor.fetchone(): await call.answer("Allaqachon bajarilgan!", show_alert=True); return
    cursor.execute("SELECT channel_id, channel_username, reward FROM tasks WHERE id=?", (task_id,)); row=cursor.fetchone()
    if not row: await call.answer("Topilmadi", show_alert=True); return
    ch_id, ch_user, reward = row
    # Haqiqiy tekshirish!
    try:
        if ch_id:
            member = await bot.get_chat_member(int(ch_id), user_id)
            if member.status not in ["member", "administrator", "creator"]:
                await call.answer("❌ Hali obuna bo'lmadingiz!", show_alert=True); return
    except:
        await call.answer("❌ Bot kanalda admin emas yoki kanal topilmadi!", show_alert=True); return
    cursor.execute("INSERT INTO user_tasks VALUES (?,?)", (user_id,task_id))
    cursor.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (reward,user_id)); conn.commit()
    await call.answer(f"✅ Tasdiqlandi! +{reward} ★ qo'shildi!", show_alert=True)
    try: await call.message.edit_text(f"✅ Vazifa bajarildi! +{reward} ★")
    except: pass

@router.message(F.text=="Referal")
async def ref_menu(message: Message):
    me=await bot.get_me()
    await message.answer(f"🔗 <b>Referal</b>\n\nHar bir do'st uchun <b>+1.0 ★</b>\n\nSizning havolangiz:\n<code>https://t.me/{me.username}?start=ref_{message.from_user.id}</code>", parse_mode="HTML")

@router.message(F.text=="VIP sotib olish")
async def vip_shop(message: Message):
    tiers=get_vip_tiers()
    kb=[[InlineKeyboardButton(text=f"{d['name']} — {d['price']} ★ ({d['mine_rate']}/kun)", callback_data=f"buy_vip_{lvl}")] for lvl,d in tiers.items() if lvl!=0]
    await message.answer("👑 <b>VIP xarid:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode="HTML")

@router.callback_query(F.data.startswith("buy_vip_"))
async def create_invoice(call: CallbackQuery):
    level=int(call.data.split("_")[2]); data=get_vip_tiers()[level]
    await bot.send_invoice(chat_id=call.from_user.id, title=data["name"], description=f"Kunlik: {data['mine_rate']} ★ | Bonus: {data['bonus_rate']} ★", payload=f"vip_pay_{level}", provider_token="", currency="XTR", prices=[LabeledPrice(label=data["name"], amount=data["price"])])
    await call.answer()

@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery): await query.answer(ok=True)

@router.message(F.successful_payment)
async def payment_success(message: Message):
    payload=message.successful_payment.invoice_payload
    if payload.startswith("vip_pay_"):
        level=int(payload.split("_")[2])
        cursor.execute("UPDATE users SET vip=MAX(vip,?) WHERE user_id=?", (level, message.from_user.id)); conn.commit()
        await message.answer(f"🎉 Yangi daraja: <b>{get_vip_tiers()[level]['name']}</b>", parse_mode="HTML")

@router.message(F.text=="Withdraw")
async def withdraw_menu(message: Message, state: FSMContext):
    await state.clear(); ensure_user(message.from_user.id); update_mining(message.from_user.id)
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (message.from_user.id,)); bal=cursor.fetchone()[0]
    cursor.execute("SELECT value FROM settings WHERE key='min_withdraw'"); min_w=float(cursor.fetchone()[0])
    if bal < min_w: await message.answer(f"⚠️ Minimal: <b>{min_w} ★</b>. Balans: <b>{bal:.2f} ★</b>", parse_mode="HTML"); return
    kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎁 Gift orqali", callback_data="wd_type_gift")],[InlineKeyboardButton(text="⭐ Post donat", callback_data="wd_type_post")]])
    await message.answer("💸 <b>Usulni tanlang:</b>", reply_markup=kb, parse_mode="HTML")

@router.callback_query(F.data.startswith("wd_type_"))
async def wd_select(call: CallbackQuery, state: FSMContext):
    method=call.data.split("_")[2]
    if method=="gift":
        # GIFT - 11 TA TO'LIQ
        kb=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💝 Yurak (15★)", callback_data="wd_gift_Yurak_15")],
            [InlineKeyboardButton(text="🧸 Ayiqcha (15★)", callback_data="wd_gift_Ayiqcha_15")],
            [InlineKeyboardButton(text="🎁 Sovg'a quti (25★)", callback_data="wd_gift_Quti_25")],
            [InlineKeyboardButton(text="🌹 Atirgul (25★)", callback_data="wd_gift_Atirgul_25")],
            [InlineKeyboardButton(text="🎂 Tort (50★)", callback_data="wd_gift_Tort_50")],
            [InlineKeyboardButton(text="💐 Guldasta (50★)", callback_data="wd_gift_Guldasta_50")],
            [InlineKeyboardButton(text="🚀 Raketa (50★)", callback_data="wd_gift_Raketa_50")],
            [InlineKeyboardButton(text="🍾 Shampan (50★)", callback_data="wd_gift_Shampan_50")],
            [InlineKeyboardButton(text="🏆 Kubok (100★)", callback_data="wd_gift_Kubok_100")],
            [InlineKeyboardButton(text="💎 Ko'k Olmos (100★)", callback_data="wd_gift_Olmos_100")],
            [InlineKeyboardButton(text="💍 Uzuk (100★)", callback_data="wd_gift_Uzuk_100")],
        ])
        await call.message.edit_text("🎁 <b>Gift tanlang:</b>", reply_markup=kb, parse_mode="HTML")
    else:
        await state.set_state(WithdrawStates.waiting_amount)
        await call.message.edit_text("⭐ Qancha yechmoqchisiz? Son yozing (masalan 20):")

@router.message(WithdrawStates.waiting_amount)
async def wd_amount(message: Message, state: FSMContext):
    try: amount=float(message.text.strip())
    except: await message.answer("Son yozing!"); return
    cursor.execute("SELECT value FROM settings WHERE key='min_withdraw'"); min_w=float(cursor.fetchone()[0])
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (message.from_user.id,)); bal=cursor.fetchone()[0]
    if amount < min_w: await message.answer(f"Minimal {min_w} ★"); return
    if amount > bal: await message.answer("Balans yetarli emas!"); return
    await state.update_data(amount=amount)
    await state.set_state(WithdrawStates.waiting_post_link2)
    await message.answer("🔗 Post linkini yuboring:")

@router.message(WithdrawStates.waiting_post_link2)
async def wd_post_submit(message: Message, state: FSMContext):
    data=await state.get_data(); amount=data.get("amount", 15.0); link=message.text.strip(); user_id=message.from_user.id
    cursor.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (amount, user_id))
    cursor.execute("INSERT INTO withdraws (user_id, amount, method, details, status) VALUES (?,?,?,?,'pending')", (user_id, amount, "Post Donat", link)); conn.commit()
    w_id=cursor.lastrowid; await state.clear()
    kb=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👤 User Profiliga O'tish", url=f"tg://user?id={user_id}")],
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"adm_wd_ok_{w_id}"), InlineKeyboardButton(text="❌ Bekor Qilish", callback_data=f"adm_wd_no_{w_id}")]
    ])
    for admin in ADMIN_IDS:
        try: await bot.send_message(admin, f"🚨 <b>Yangi Post Donat!</b>\nUser: <code>{user_id}</code>\nMiqdor: <b>{amount} ★</b>\nLink: {link}", reply_markup=kb, parse_mode="HTML")
        except: pass
    await message.answer("✅ So'rov adminga yuborildi.")

@router.callback_query(F.data.startswith("wd_gift_"))
async def wd_gift_submit(call: CallbackQuery):
    _,_,name,price_str=call.data.split("_"); price=int(price_str); user_id=call.from_user.id; update_mining(user_id)
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)); bal=cursor.fetchone()[0]
    if bal < price: await call.answer("Balans yetarli emas!", show_alert=True); return
    cursor.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (price, user_id))
    cursor.execute("INSERT INTO withdraws (user_id, amount, method, details, status) VALUES (?,?,?,?,'pending')", (user_id, price, "Gift", name)); conn.commit()
    w_id=cursor.lastrowid
    kb=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👤 User Profiliga O'tish", url=f"tg://user?id={user_id}")],
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"adm_wd_ok_{w_id}"), InlineKeyboardButton(text="❌ Bekor Qilish", callback_data=f"adm_wd_no_{w_id}")]
    ])
    for admin in ADMIN_IDS:
        try: await bot.send_message(admin, f"🚨 <b>Yangi Gift!</b>\nUser: <code>{user_id}</code>\nGift: <b>{name}</b>\nMiqdor: <b>{price} ★</b>", reply_markup=kb, parse_mode="HTML")
        except: pass
    await call.message.edit_text(f"✅ <b>{name}</b> ({price} ★) so'rovi yuborildi.", parse_mode="HTML")

@router.message(F.text=="Admin panel")
async def admin_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS: return
    kb=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Statistika", callback_data="adm_stats"), InlineKeyboardButton(text="👑 VIP narx", callback_data="adm_vip_edit")],
        [InlineKeyboardButton(text="🎁 Bonusni o'zgartirish", callback_data="adm_bonus_edit"), InlineKeyboardButton(text="⛏ Mining tezligi", callback_data="adm_mine_edit")],
        [InlineKeyboardButton(text="➕ Zadaniya qo'shish", callback_data="adm_task_add"), InlineKeyboardButton(text="🗑 Zadaniya o'chirish", callback_data="adm_task_del")],
        [InlineKeyboardButton(text="💰 Min Withdraw", callback_data="adm_minwd"), InlineKeyboardButton(text="🎁 Balans berish", callback_data="adm_give")],
        [InlineKeyboardButton(text="⛔ Ban / Unban", callback_data="adm_ban"), InlineKeyboardButton(text="📣 Hammaga xabar", callback_data="adm_broadcast")],
        [InlineKeyboardButton(text="📋 Vazifalar ro'yxati", callback_data="adm_tasks_list")],
        [InlineKeyboardButton(text="➕ Majburiy obuna qo'shish", callback_data="adm_force_add")],
        [InlineKeyboardButton(text="🗑 Majburiy obuna o'chirish", callback_data="adm_force_del"), InlineKeyboardButton(text="📋 Majburiy obunalar", callback_data="adm_force_list")],
    ])
    await message.answer("🛠 <b>Admin Panel:</b>", reply_markup=kb, parse_mode="HTML")

@router.callback_query(F.data=="adm_stats")
async def adm_stats(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS: return
    cursor.execute("SELECT COUNT(*) FROM users"); u=cursor.fetchone()[0]
    cursor.execute("SELECT SUM(balance) FROM users"); tot=cursor.fetchone()[0] or 0
    cursor.execute("SELECT COUNT(*) FROM withdraws WHERE status='pending'"); pend=cursor.fetchone()[0]
    await call.message.edit_text(f"📊 <b>Statistika:</b>\n\n👥 Userlar: <b>{u}</b>\n💰 Jami balans: <b>{tot:.2f} ★</b>\n⏳ Kutilayotgan withdraw: <b>{pend}</b>", parse_mode="HTML")

@router.callback_query(F.data=="adm_vip_edit")
async def adm_vip_edit(call: CallbackQuery, state: FSMContext):
    tiers=get_vip_tiers(); txt="👑 Qaysi VIP narxini o'zgartirmoqchisiz? Raqamini yozing (1-10):\n\n"
    for lvl,d in tiers.items():
        if lvl!=0: txt+=f"{lvl}. {d['name']} - {d['price']}★\n"
    await call.message.answer(txt); await state.set_state(AdminStates.edit_vip_level)

@router.message(AdminStates.edit_vip_level)
async def adm_vip_level_get(message: Message, state: FSMContext):
    try: lvl=int(message.text.strip())
    except: await message.answer("Raqam yozing!"); return
    await state.update_data(level=lvl); await state.set_state(AdminStates.edit_vip_price)
    await message.answer(f"VIP {lvl} uchun yangi narxni yozing:")

@router.message(AdminStates.edit_vip_price)
async def adm_vip_price_get(message: Message, state: FSMContext):
    try: price=int(message.text.strip())
    except: await message.answer("Raqam yozing!"); return
    data=await state.get_data(); lvl=data["level"]
    cursor.execute("UPDATE vip_tiers SET price_stars=? WHERE level=?", (price, lvl)); conn.commit(); await state.clear()
    await message.answer(f"✅ VIP {lvl} narxi {price}★ ga o'zgartirildi.")

@router.callback_query(F.data=="adm_bonus_edit")
async def adm_bonus_edit(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in ADMIN_IDS: return
    tiers=get_vip_tiers()
    txt="🎁 Qaysi VIP bonusini o'zgartirmoqchisiz? Raqamini yozing (0-10):\n\n"
    for lvl,d in tiers.items():
        txt+=f"{lvl}. {d['name']} - Bonus: {d['bonus_rate']}★\n"
    await call.message.answer(txt); await state.set_state(AdminStates.edit_bonus_level)

@router.message(AdminStates.edit_bonus_level)
async def adm_bonus_level_get(message: Message, state: FSMContext):
    try: lvl=int(message.text.strip())
    except: await message.answer("Raqam yozing!"); return
    await state.update_data(level=lvl); await state.set_state(AdminStates.edit_bonus_amount)
    await message.answer(f"VIP {lvl} uchun yangi BONUS yozing (masalan 1.5):")

@router.message(AdminStates.edit_bonus_amount)
async def adm_bonus_amount_get(message: Message, state: FSMContext):
    try: bonus=float(message.text.strip())
    except: await message.answer("Son yozing!"); return
    data=await state.get_data(); lvl=data["level"]
    cursor.execute("UPDATE vip_tiers SET daily_bonus=? WHERE level=?", (bonus, lvl)); conn.commit(); await state.clear()
    await message.answer(f"✅ VIP {lvl} bonusi {bonus}★ ga o'zgartirildi.")

@router.callback_query(F.data=="adm_mine_edit")
async def adm_mine_edit(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in ADMIN_IDS: return
    tiers=get_vip_tiers()
    txt="⛏ Qaysi VIP mining tezligini o'zgartirmoqchisiz? Raqamini yozing (0-10):\n\n"
    for lvl,d in tiers.items():
        txt+=f"{lvl}. {d['name']} - Mining: {d['mine_rate']}★/kun\n"
    await call.message.answer(txt); await state.set_state(AdminStates.edit_mine_level)

@router.message(AdminStates.edit_mine_level)
async def adm_mine_level_get(message: Message, state: FSMContext):
    try: lvl=int(message.text.strip())
    except: await message.answer("Raqam yozing!"); return
    await state.update_data(level=lvl); await state.set_state(AdminStates.edit_mine_amount)
    await message.answer(f"VIP {lvl} uchun yangi MINING tezligi yozing (kuniga necha ★, masalan 2.5):")

@router.message(AdminStates.edit_mine_amount)
async def adm_mine_amount_get(message: Message, state: FSMContext):
    try: rate=float(message.text.strip())
    except: await message.answer("Son yozing!"); return
    data=await state.get_data(); lvl=data["level"]
    cursor.execute("UPDATE vip_tiers SET daily_mine=? WHERE level=?", (rate, lvl)); conn.commit(); await state.clear()
    await message.answer(f"✅ VIP {lvl} mining tezligi {rate}★/kun ga o'zgartirildi.")

@router.callback_query(F.data=="adm_minwd")
async def adm_minwd(call: CallbackQuery, state: FSMContext):
    await call.message.answer("Yangi minimal withdraw yozing:"); await state.set_state(AdminStates.edit_min_wd)

@router.message(AdminStates.edit_min_wd)
async def adm_minwd_get(message: Message, state: FSMContext):
    try: v=float(message.text.strip())
    except: await message.answer("Son yozing!"); return
    cursor.execute("UPDATE settings SET value=? WHERE key='min_withdraw'", (str(v),)); conn.commit(); await state.clear()
    await message.answer(f"✅ Min Withdraw {v}★ ga o'zgartirildi.")

# --- VAZIFA QO'SHISH - SILKA + KANAL + NARX ---
@router.callback_query(F.data=="adm_task_add")
async def adm_task_add(call: CallbackQuery, state: FSMContext):
    await call.message.answer("📝 Yangi vazifa nomini yozing:"); await state.set_state(AdminStates.add_task_title)

@router.message(AdminStates.add_task_title)
async def adm_task_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(AdminStates.add_task_link)
    await message.answer("🔗 Endi silkani yuboring (masalan https://t.me/kanal):")

@router.message(AdminStates.add_task_link)
async def adm_task_link(message: Message, state: FSMContext):
    await state.update_data(link=message.text.strip())
    await state.set_state(AdminStates.add_task_channel)
    await message.answer("📢 Endi kanal username ni yozing (@ bilan, masalan @kanal):")

@router.message(AdminStates.add_task_channel)
async def adm_task_channel(message: Message, state: FSMContext):
    username = message.text.strip()
    try:
        chat = await bot.get_chat(username)
        await state.update_data(channel_username=username, channel_id=str(chat.id))
    except:
        await state.update_data(channel_username=username, channel_id="")
        await message.answer("⚠️ Kanal topilmadi, lekin davom etamiz. Bot kanalda admin ekanini tekshir!")
    await state.set_state(AdminStates.add_task_reward)
    await message.answer("💰 Mukofotni yozing (masalan 2.5):")

@router.message(AdminStates.add_task_reward)
async def adm_task_reward(message: Message, state: FSMContext):
    try: rew=float(message.text.strip())
    except: await message.answer("Son yozing!"); return
    data=await state.get_data()
    cursor.execute("INSERT INTO tasks (title, link, channel_username, channel_id, reward) VALUES (?,?,?,?,?)",
                   (data["title"], data["link"], data.get("channel_username",""), data.get("channel_id",""), rew))
    conn.commit(); await state.clear()
    await message.answer(f"✅ Vazifa qo'shildi:\n{data['title']} (+{rew}★)\nSilka: {data['link']}")

@router.callback_query(F.data=="adm_tasks_list")
async def adm_tasks_list(call: CallbackQuery):
    cursor.execute("SELECT id, title, reward, link FROM tasks"); tasks=cursor.fetchall()
    if not tasks: await call.message.answer("Vazifa yo'q."); return
    txt="📋 Vazifalar:\n\n"+"\n".join([f"ID {t[0]}: {t[1]} - {t[2]}★\n{t[3]}" for t in tasks])
    await call.message.answer(txt)

@router.callback_query(F.data=="adm_task_del")
async def adm_task_del(call: CallbackQuery, state: FSMContext):
    await call.message.answer("O'chirmoqchi bo'lgan vazifa ID sini yozing:"); await state.set_state(AdminStates.del_task_id)

@router.message(AdminStates.del_task_id)
async def adm_task_del_get(message: Message, state: FSMContext):
    try: tid=int(message.text.strip())
    except: await message.answer("ID yozing!"); return
    cursor.execute("DELETE FROM tasks WHERE id=?", (tid,)); cursor.execute("DELETE FROM user_tasks WHERE task_id=?", (tid,)); conn.commit(); await state.clear()
    await message.answer(f"✅ Vazifa {tid} o'chirildi.")

# --- MAJBURIY OBUNA - ADMIN ---
@router.callback_query(F.data=="adm_force_add")
async def force_add(call: CallbackQuery, state: FSMContext):
    await call.message.answer("📢 Kanal username ni yoz (@ bilan, masalan @meningkanalim):")
    await state.set_state(AdminStates.force_add_username)

@router.message(AdminStates.force_add_username)
async def force_add_get(message: Message, state: FSMContext):
    username = message.text.strip()
    try:
        chat = await bot.get_chat(username)
        cursor.execute("INSERT INTO forced_channels (channel_id, username, title) VALUES (?,?,?)",
                       (str(chat.id), username, chat.title))
        conn.commit()
        await message.answer(f"✅ Qo'shildi: {chat.title} ({username})")
    except:
        await message.answer("❌ Topilmadi! Bot kanalda adminmi? Tekshir!")
    await state.clear()

@router.callback_query(F.data=="adm_force_list")
async def force_list(call: CallbackQuery):
    cursor.execute("SELECT id, title, username FROM forced_channels")
    rows = cursor.fetchall()
    if not rows:
        await call.message.answer("Majburiy obuna yo'q."); return
    txt = "📋 Majburiy obunalar:\n\n" + "\n".join([f"ID {r[0]}: {r[1]} - {r[2]}" for r in rows])
    await call.message.answer(txt)

@router.callback_query(F.data=="adm_force_del")
async def force_del(call: CallbackQuery, state: FSMContext):
    await call.message.answer("O'chirmoqchi bo'lgan ID ni yoz:")
    await state.set_state(AdminStates.force_del_id)

@router.message(AdminStates.force_del_id)
async def force_del_get(message: Message, state: FSMContext):
    try: fid=int(message.text.strip())
    except: await message.answer("ID yozing!"); return
    cursor.execute("DELETE FROM forced_channels WHERE id=?", (fid,)); conn.commit(); await state.clear()
    await message.answer("✅ O'chirildi!")

@router.callback_query(F.data=="adm_give")
async def adm_give(call: CallbackQuery, state: FSMContext):
    await call.message.answer("Balans bermoqchi bo'lgan user ID sini yozing:"); await state.set_state(AdminStates.give_balance_id)

@router.message(AdminStates.give_balance_id)
async def adm_give_id(message: Message, state: FSMContext):
    try: uid=int(message.text.strip())
    except: await message.answer("ID yozing!"); return
    await state.update_data(uid=uid); await state.set_state(AdminStates.give_balance_amount)
    await message.answer("Qancha balans? Manfiy yozsangiz ayiriladi (masalan -10):")

@router.message(AdminStates.give_balance_amount)
async def adm_give_amount(message: Message, state: FSMContext):
    try: amt=float(message.text.strip())
    except: await message.answer("Son yozing!"); return
    data=await state.get_data()
    cursor.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amt, data["uid"])); conn.commit(); await state.clear()
    await message.answer(f"✅ User {data['uid']} ga {amt}★ berildi.")
    try: await bot.send_message(data["uid"], f"💰 Admin sizga {amt}★ berdi!")
    except: pass

@router.callback_query(F.data=="adm_ban")
async def adm_ban(call: CallbackQuery, state: FSMContext):
    await call.message.answer("Ban qilmoqchi / ochmoqchi bo'lgan user ID sini yozing:"); await state.set_state(AdminStates.ban_id)

@router.message(AdminStates.ban_id)
async def adm_ban_get(message: Message, state: FSMContext):
    try: uid=int(message.text.strip())
    except: await message.answer("ID yozing!"); return
    cursor.execute("SELECT banned FROM users WHERE user_id=?", (uid,)); r=cursor.fetchone()
    if not r: await message.answer("User topilmadi."); await state.clear(); return
    new=0 if r[0]==1 else 1
    cursor.execute("UPDATE users SET banned=? WHERE user_id=?", (new, uid)); conn.commit(); await state.clear()
    await message.answer(f"✅ User {uid} {'banlandi' if new==1 else 'bandan ochildi'}.")

@router.callback_query(F.data=="adm_broadcast")
async def adm_broadcast(call: CallbackQuery, state: FSMContext):
    await call.message.answer("Hammaga yuboriladigan xabar matnini yozing:"); await state.set_state(AdminStates.broadcast_text)

@router.message(AdminStates.broadcast_text)
async def adm_broadcast_send(message: Message, state: FSMContext):
    text=message.text; await state.clear()
    cursor.execute("SELECT user_id FROM users WHERE banned=0"); users=cursor.fetchall()
    count=0
    for (uid,) in users:
        try: await bot.send_message(uid, text); count+=1
        except: pass
    await message.answer(f"✅ {count} ta userga yuborildi.")

@router.callback_query(F.data.startswith("adm_wd_"))
async def adm_wd_action(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS: return
    _,_,action,w_id_str=call.data.split("_"); w_id=int(w_id_str)
    cursor.execute("SELECT user_id, amount, method, details, status FROM withdraws WHERE id=?", (w_id,)); w=cursor.fetchone()
    if not w: await call.answer("Topilmadi", show_alert=True); return
    u_id, amount, method, details, status = w
    if status!="pending": await call.answer("Allaqachon ko'rilgan", show_alert=True); return
    if action=="ok":
        cursor.execute("UPDATE withdraws SET status='approved' WHERE id=?", (w_id,)); conn.commit()
        try:
            await bot.send_message(CHECK_CHANNEL_ID, f"✅ <b>To'lov amalga oshirildi!</b>\n\n👤 User: <code>{u_id}</code>\n🎁 Usul: {method} ({details})\n⭐ Miqdor: <b>{amount} ★</b>", parse_mode="HTML")
        except: pass
        try: await bot.send_message(u_id, f"🎉 {amount} ★ yechish so'rovingiz tasdiqlandi!")
        except: pass
        await call.message.edit_text("✅ Tasdiqlandi.")
    else:
        cursor.execute("UPDATE withdraws SET status='rejected' WHERE id=?", (w_id,))
        cursor.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, u_id)); conn.commit()
        try: await bot.send_message(u_id, "❌ So'rovingiz rad etildi. Balans qaytarildi.")
        except: pass
        await call.message.edit_text("❌ Rad etildi.")

async def main():
    logging.basicConfig(level=logging.INFO)
    async def handle(request):
        return web.Response(text="Bot ishlayapti!")
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    await dp.start_polling(bot)

if __name__=="__main__":
    asyncio.run(main())
