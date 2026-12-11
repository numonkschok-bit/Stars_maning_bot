import os, sqlite3, asyncio, threading, json
from datetime import datetime, timedelta, date
from flask import Flask
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, StateFilter
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, ReplyKeyboardMarkup, KeyboardButton
from aiogram.fsm.context import FSMContext

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHEK_CHANNEL_ID = os.getenv("CHEK_CHANNEL_ID", "")
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

app = Flask(__name__)
@app.route('/')
def alive(): return "Bot tirik!"
threading.Thread(target=lambda: app.run(host="0.0.0.0", port=int(os.getenv("PORT", 10000))), daemon=True).start()

# --- KANALLAR ---
if os.path.exists("kanallar.json"):
    KANALLAR = json.loads(open("kanallar.json").read())
else: KANALLAR = []
def save_kanal():
    open("kanallar.json","w").write(json.dumps(KANALLAR))

# --- DB ---
db = sqlite3.connect("bot.db", check_same_thread=False)
cur = db.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0,
    ref_by INTEGER, refs INTEGER DEFAULT 0, vip TEXT DEFAULT 'NO',
    vip_until TEXT, vip_days_left INTEGER DEFAULT 0,
    free_withdraw INTEGER DEFAULT 0, total_earned REAL DEFAULT 0, last_daily TEXT DEFAULT '')""")
cur.execute("""CREATE TABLE IF NOT EXISTS pending(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, type TEXT, amount REAL, gift TEXT, status TEXT DEFAULT 'wait')""")
db.commit()

VIPS = {
    "VIP0": {"price": 15, "daily": 2, "days": 5},
    "VIP1": {"price": 60, "daily": 12, "days": 7},
    "VIP2": {"price": 150, "daily": 20, "days": 10},
    "VIP3": {"price": 500, "daily": 25, "days": 30},
    "VIP4": {"price": 1000, "daily": 50, "days": 30},
}
GIFTS = {
    "ayiqcha": ("🧸 Ayiqcha", 15), "yurakcha": ("❤️ Yurakcha", 15),
    "atirgul": ("🌹 Atirgul", 25), "quti": ("🎁 Quti", 25),
    "tort": ("🎂 Tort", 50), "raketa": ("🚀 Raketa", 50),
    "kubok": ("🏆 Kubok", 100), "olmos": ("💎 Olmos", 100),
}

def get_user(uid):
    cur.execute("SELECT * FROM users WHERE id=?", (uid,))
    r = cur.fetchone()
    if not r:
        cur.execute("INSERT INTO users(id) VALUES(?)", (uid,)); db.commit()
        return get_user(uid)
    return r

async def obuna_tekshir(uid):
    if not KANALLAR: return True
    for kanal in KANALLAR:
        try:
            m = await bot.get_chat_member(kanal, uid)
            if m.status in ["left", "kicked"]: return False
        except: return False
    return True
    
def kb_main():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="💎 VIP Sotib Olish"), KeyboardButton(text="💰 Balans")],
        [KeyboardButton(text="👥 Referal"), KeyboardButton(text="💸 Pul Chiqarish")],
        [KeyboardButton(text="🎁 Kunlik Bonus")],
    ], resize_keyboard=True)


def kb_obuna():
    btns = []
    for k in KANALLAR:
        btns.append([InlineKeyboardButton(text=f"📢 {k} ga obuna bo'lish", url=f"https://t.me/{k.replace('@','')}")])
    btns.append([InlineKeyboardButton(text="✅ Obuna bo'ldim, tekshir", callback_data="check_obuna")])
    return InlineKeyboardMarkup(inline_keyboard=btns)

@dp.message(CommandStart())
async def start(m: types.Message):
    uid = m.from_user.id
    get_user(uid)
    args = m.text.split()
    if len(args) > 1 and args[1].isdigit():
        ref_id = int(args[1])
        if ref_id != uid:
            u = get_user(uid)
            if not u[3]:
                cur.execute("UPDATE users SET ref_by=? WHERE id=?", (ref_id, uid))
                cur.execute("UPDATE users SET refs=refs+1 WHERE id=?", (ref_id,)); db.commit()
                r = get_user(ref_id)
                if r[4] >= 5 and r[5] == 'NO':
                    cur.execute("UPDATE users SET vip='VIP0', vip_until=?, vip_days_left=5, free_withdraw=1 WHERE id=?",
                                ((datetime.now()+timedelta(days=5)).isoformat(), ref_id)); db.commit()
                    await bot.send_message(ref_id, "🎉 Tabriklaymiz! 5 referal to'ldi! VIP0 ochildi + 1 marta chiqarish!")
    if not await obuna_tekshir(uid):
        await m.answer("🔐 Botdan foydalanish uchun avval kanallarga obuna bo'ling!", reply_markup=kb_obuna())
        return
    await m.answer_photo(types.FSInputFile("start.jpg"), caption=f"👋 Salom, {m.from_user.first_name}!\n💰 Balans: {get_user(uid)[2]} ⭐\nDo'stlaringni chaqir, VIP ol, pul ishlab!", reply_markup=kb_main())

@dp.callback_query(F.data=="check_obuna")
async def check_obuna(c: types.CallbackQuery):
    if await obuna_tekshir(c.from_user.id):
        await c.message.edit_text(f"✅ Obuna tasdiqlandi!\n💰 Balans: {get_user(c.from_user.id)[2]} ⭐", reply_markup=kb_main())
    else:
        await c.answer("❌ Hali obuna bo'lmading! Avval kanalga obuna bo'l!", show_alert=True)
@dp.message(F.text=="💰 Balans")
async def bal(m: types.Message):
    u = get_user(m.from_user.id)
    await m.answer(f"💰 Balans: {u[2]} ⭐\n💎 VIP: {u[5]}\n👥 Referal: {u[4]} ta", reply_markup=kb_main())
@dp.message(F.text=="👥 Referal")
async def ref(m: types.Message):
    uid = m.from_user.id
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={uid}"
    await m.answer("Referal link:")
    await m.answer(link)
    await m.answer("5 referal = VIP0 + 1 marta chiqarish!", reply_markup=kb_main())

@dp.message(F.text=="💎 VIP Sotib Olish")
async def vip(m: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="VIP0 - 15 ⭐ | 2 ⭐/kun 5 kun", callback_data="buy_VIP0")],
        [InlineKeyboardButton(text="VIP1 - 60 ⭐ | 12 ⭐/kun 7 kun", callback_data="buy_VIP1")],
        [InlineKeyboardButton(text="VIP2 - 150 ⭐ | 20 ⭐/kun 10 kun", callback_data="buy_VIP2")],
        [InlineKeyboardButton(text="VIP3 - 500 ⭐ | 25 ⭐/kun 30 kun", callback_data="buy_VIP3")],
        [InlineKeyboardButton(text="VIP4 - 1000 ⭐ | 50 ⭐/kun 30 kun", callback_data="buy_VIP4")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back")],
    ])
    await m.answer("💎 VIP tanla, To'lovni Stars bilan qilasan, admin tasdiqlaydi:", reply_markup=kb)
    
@dp.callback_query(F.data.startswith("buy_"))
async def buy(c: types.CallbackQuery):
    vip = c.data.replace("buy_", "")
    price = VIPS[vip]["price"]
    await bot.send_invoice(
        chat_id=c.from_user.id,
        title=f"💎 {vip} VIP",
        description=f"{vip} sotib olish - {price} ⭐",
        payload=f"vip_{vip}",
        currency="XTR",
        prices=[LabeledPrice(label=vip, amount=price)]
    )
    await c.answer()
@dp.pre_checkout_query()
async def pre_checkout(pre):
    await pre.answer(ok=True)

@dp.message(F.successful_payment)
async def success_pay(m: Message):
  vip = m.successful_payment.invoice_payload.replace("vip_", "")
  get_user(m.from_user.id)
  days = VIPS[vip]["days"]
  until = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
  cur.execute("UPDATE users SET vip=?, vip_until=?, vip_days_left=? WHERE id=?", (vip, until, days, m.from_user.id))
  db.commit()
  await m.answer(f"✅ To'lov qabul qilindi! {vip} yoqildi! 💎 Stars botga tushdi ⭐")
  await bot.send_message(ADMIN_ID, f"🆕 {m.from_user.first_name} {vip} sotib oldi, Stars keldi ⭐")
@dp.message(F.text=="💸 Pul Chiqarish")
async def wd(m: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📮 Postga (Stars)", callback_data="wd_post")],
        [InlineKeyboardButton(text="🎁 Gift orqali", callback_data="wd_gift")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back")],
    ])
    await m.answer("Qaysi usulda chiqarasiz?", reply_markup=kb)
    
@dp.callback_query(F.data=="wd_gift")
async def wd_gift(c: types.CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧸 Ayiqcha - 15 ⭐", callback_data="gift_ayiqcha"), InlineKeyboardButton(text="❤️ Yurakcha - 15 ⭐", callback_data="gift_yurakcha")],
        [InlineKeyboardButton(text="🌹 Atirgul - 25 ⭐", callback_data="gift_atirgul"), InlineKeyboardButton(text="🎁 Quti - 25 ⭐", callback_data="gift_quti")],
        [InlineKeyboardButton(text="🎂 Tort - 50 ⭐", callback_data="gift_tort"), InlineKeyboardButton(text="🚀 Raketa - 50 ⭐", callback_data="gift_raketa")],
        [InlineKeyboardButton(text="🏆 Kubok - 100 ⭐", callback_data="gift_kubok"), InlineKeyboardButton(text="💎 Olmos - 100 ⭐", callback_data="gift_olmos")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back")],
    ])
    await c.message.edit_text("🎁 O'zingga yoqqan sovg'ani tanla, !", reply_markup=kb)

@dp.callback_query(F.data.startswith("gift_"))
async def gift_do(c: types.CallbackQuery):
    key = c.data.replace("gift_", "")
    name, price = GIFTS[key]
    u = get_user(c.from_user.id)
    can = (u[5] != 'NO') or (u[8] > 0)
    if not can:
        await c.answer("❌ Avval 5 referal to'plang yoki VIP oling!", show_alert=True); return
    if u[2] < price:
        await c.answer(f"❌ Balans yetmaydi! Kerak: {price} ⭐", show_alert=True); return
    cur.execute("INSERT INTO pending(user_id,type,amount,gift) VALUES(?,?,?,?)", (c.from_user.id, "GIFT", price, name)); db.commit()
    pid = cur.lastrowid
    cur.execute("UPDATE users SET balance=balance-? WHERE id=?", (price, c.from_user.id)); db.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"admin_ok_{pid}"), InlineKeyboardButton(text="❌ Rad", callback_data=f"admin_no_{pid}")]])
    user = f"@{c.from_user.username}" if c.from_user.username else f"{c.from_user.first_name}"
    await bot.send_message(ADMIN_ID, f"🎁 Gift Chiqarish!\n👤 User: {user}\n🆔 ID: {c.from_user.id}\n🎁 {name} - {price} ⭐\nID: {pid}", reply_markup=kb)   
    await c.message.edit_text(f"✅ So'rov yuborildi! {name} - {price} ⭐. Admin tasdiqlasa sovg'a keladi!", reply_markup=kb_main())

@dp.callback_query(F.data=="wd_post")
async def wd_post(c: types.CallbackQuery):
    await c.message.edit_text("📮 Postga chiqarish uchun summani yozing:\n10 dan 1000000 gacha. Masalan: 100", reply_markup=kb_main())

@dp.message(F.text.regexp(r"^\d+$"))
async def amount_handler(m: types.Message, state: FSMContext):
    if m.from_user.id == ADMIN_ID: return
    amt = int(m.text)
    if not (10 <= amt <= 1000000): return
    u = get_user(m.from_user.id)
    if u[2] < amt:
        await m.answer("❌ Balans yetmaydi!"); return
    if u[5] == 'NO' and u[8] <= 0:
        await m.answer("❌ VIPSIZ faqat 1 marta, 5 referal kerak!"); return
    await state.update_data(amt=amt)
    await m.answer("📎 Endi post manzilini yuboring (silka):")
    await state.set_state("wait_link")
@dp.message(StateFilter("wait_link"))
async def link_handler(m: types.Message, state: FSMContext):
    data = await state.get_data()
    amt = data['amt']
    link = m.text
    cur.execute("INSERT INTO pending(user_id,type,amount,gift) VALUES(?,?,?,?)", (m.from_user.id, "POST", amt, link)); db.commit()
    pid = cur.lastrowid
    cur.execute("UPDATE users SET balance=balance-? WHERE id=?", (amt, m.from_user.id)); db.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"admin_ok_{pid}"), InlineKeyboardButton(text="❌ Rad", callback_data=f"admin_no_{pid}")]])
    user = f"@{m.from_user.username}" if m.from_user.username else f"{m.from_user.first_name}"
    await bot.send_message(ADMIN_ID, f"💸 Post Chiqarish!\n👤 User: {user}\n🆔 ID: {m.from_user.id}\n💰 {amt} ⭐\n📎 Manzil: {link}\nID: {pid}", reply_markup=kb)
    await m.answer("✅ So'rov adminga yuborildi, 24 soat ichida starsingiz tulanadi!")
    await state.clear()

@dp.callback_query(F.data.startswith("admin_ok_"))
async def admin_ok(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID: return
    pid = int(c.data.replace("admin_ok_", ""))
    cur.execute("SELECT * FROM pending WHERE id=?", (pid,)); p = cur.fetchone()
    if not p or p[5] != 'wait': return
    uid, typ, amt, gift = p[1], p[2], p[3], p[4]
    if typ == "VIP":
        v = VIPS[gift]
        cur.execute("UPDATE users SET vip=?, vip_until=?, vip_days_left=? WHERE id=?", (gift, (datetime.now()+timedelta(days=v["days"])).isoformat(), v["days"], uid))
        ref = get_user(uid)[3]
        if ref:
            bonus = amt * 0.25
            cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (bonus, ref))
            await bot.send_message(ref, f"🎉 Referalingiz VIP oldi! Sizga +{bonus} ⭐ bonus!")
        await bot.send_message(uid, f"🎉 {gift} faollashtirildi! Har kuni {v['daily']} ⭐ olasiz!")
    else:
        cur.execute("UPDATE users SET free_withdraw=MAX(0,free_withdraw-1) WHERE id=?", (uid,))
        vip_name = get_user(uid)[5]
        try:
            if CHEK_CHANNEL_ID:
                await bot.send_message(CHEK_CHANNEL_ID, f"✅ Yangi To'lov!\n🆔 ID: {uid}\n💰 {amt} ⭐ chiqardi\n💎 {vip_name}\n📎 Manzil: {gift}\n🕐 {datetime.now().strftime('%d.%m.%Y %H:%M')}")   
        except: pass
        await bot.send_message(uid, f"✅ To'lovingiz tasdiqlandi! {amt} ⭐ {gift}")
    cur.execute("UPDATE pending SET status='ok' WHERE id=?", (pid,)); db.commit()
    await c.message.edit_text(f"✅ Tasdiqlandi! ID: {pid}")

@dp.callback_query(F.data.startswith("admin_no_"))
async def admin_no(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID: return
    pid = int(c.data.replace("admin_no_", ""))
    cur.execute("SELECT * FROM pending WHERE id=?", (pid,)); p = cur.fetchone()
    if not p or p[5] != 'wait': return
    if p[2] != "VIP":
        cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (p[3], p[1]))
    cur.execute("UPDATE pending SET status='no' WHERE id=?", (pid,)); db.commit()
    await bot.send_message(p[1], "❌ So'rovingiz rad etildi! Pul qaytarildi.")
    await c.message.edit_text(f"❌ Rad etildi! ID: {pid}")

@dp.message(F.text=="🎁 Kunlik Bonus")
async def daily(m: types.Message):
    u = get_user(m.from_user.id)
    if u[5] == 'NO' or u[7] <= 0:
        await m.answer("❌ VIP yo'q yoki VIP muddati tugagan!", show_alert=True); return
    today = date.today().isoformat()
    if u[10] == today:
        await m.answer("❌ Bugun bonusni olding! Ertaga yana kel!", show_alert=True); return
    daily_amt = VIPS[u[5]]["daily"]
    cur.execute("UPDATE users SET balance=balance+?, total_earned=total_earned+?, vip_days_left=vip_days_left-1, last_daily=? WHERE id=?", (daily_amt, daily_amt, today, m.from_user.id))
    db.commit()
    await m.answer(f"🎁 Kunlik bonus: +{daily_amt} ⭐\nBalans: ...", reply_markup=kb_main()) 

@dp.callback_query(F.data=="back")
async def back(c: types.CallbackQuery):
    await c.message.delete()
    await c.message.answer("🏠 Asosiy menyu", reply_markup=kb_main())
    await c.answer()
# --- ADMIN PANEL ---
@dp.message(F.text == "/admin")
async def admin_panel(m: types.Message):
    if m.from_user.id != ADMIN_ID: return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔐 Kanallar", callback_data="admin_kanallar")],
        [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stat")],
        [InlineKeyboardButton(text="📣 Hammaga xabar", callback_data="admin_broadcast")],
    ])
    await m.answer("🛠 Admin panel:", reply_markup=kb)

@dp.callback_query(F.data=="admin_stat")
async def admin_stat(c: types.CallbackQuery):
    cur.execute("SELECT COUNT(*), SUM(balance) FROM users"); r = cur.fetchone()
    cur.execute("SELECT COUNT(*) FROM pending WHERE status='wait'"); w = cur.fetchone()
    await c.answer(f"📊 Statistika:\n👥 Odamlar: {r[0]} ta\n💰 Jami balans: {r[1] or 0} ⭐\n⏳ Kutilayotgan: {w[0]} ta", show_alert=True)

@dp.callback_query(F.data=="admin_kanallar")
async def admin_kanallar(c: types.CallbackQuery):
    if not KANALLAR:
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="➕ Kanal qo'shish", callback_data="maj_kanal")]])
        await c.message.edit_text("Hozir majburiy obuna yo'q.", reply_markup=kb); return
    btns = []
    for i, kanal in enumerate(KANALLAR):
        btns.append([InlineKeyboardButton(text=f"📢 {kanal}", url=f"https://t.me/{kanal.replace('@','')}"), InlineKeyboardButton(text="❌ O'chirish", callback_data=f"del_kanal_{i}")])
    btns.append([InlineKeyboardButton(text="➕ Yangi kanal qo'shish", callback_data="maj_kanal")])
    await c.message.edit_text("🔐 Kanallar ro'yxati:", reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))

@dp.callback_query(F.data=="maj_kanal")
async def maj_kanal(c: types.CallbackQuery):
    await c.message.edit_text("📢 Yangi kanal username ni yuboring:\nMasalan: @kinonk_kod\nBekor qilish: /admin")

@dp.callback_query(F.data.startswith("del_kanal_"))
async def del_kanal(c: types.CallbackQuery):
    idx = int(c.data.replace("del_kanal_", ""))
    if idx < len(KANALLAR):
        o = KANALLAR.pop(idx); save_kanal()
        await c.answer(f"{o} o'chirildi ✅")
        await c.message.edit_text(f"✅ {o} o'chirildi!")
    else: await c.answer("Topilmadi!")

@dp.callback_query(F.data=="admin_broadcast")
async def admin_broadcast(c: types.CallbackQuery):
    await c.message.edit_text("📣 Hammaga yubormoqchi bo'lgan xabaringni yoz:\n(Matn yuborsang, hamma userga boradi)")

@dp.message(F.text.startswith("@"))
async def add_kanal(m: types.Message):
    if m.from_user.id != ADMIN_ID: return
    kanal = m.text.strip()
    if kanal not in KANALLAR:
        KANALLAR.append(kanal); save_kanal()
        await m.answer(f"✅ {kanal} qo'shildi!")
    else: await m.answer("Bu kanal allaqachon bor!")
@dp.message(F.text.startswith("/give"))
async def give(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        await m.answer("❌ Sen admin emassan!")
        return
    try:
        parts = m.text.split()
        username = parts[1].replace("@", "")  # @jahd -> jahd
        amount = float(parts[2])

        # Username bo'yicha qidiramiz
        cur.execute("SELECT id FROM users WHERE username=?", (username,))
        row = cur.fetchone()
        if not row:
            await m.answer(f"❌ @{username} botga hali /start bosmagan!")
            return

        user_id = row[0]
        cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (amount, user_id))
        db.commit()
        await m.answer(f"✅ @{username} ga {amount} ⭐ berildi!")
        await bot.send_message(user_id, f"🎁 Admin sizga {amount} ⭐ yubordi!")
    except:
        await m.answer("❌ Shunaqa yoz: /give @username MIQDOR\nMasalan: /give @news 100")
async def main():
    await dp.start_polling(bot)
if __name__ == "__main__":
    asyncio.run(main())
