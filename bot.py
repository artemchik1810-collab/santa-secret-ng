import os
import sqlite3
import random
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters,
)

TOKEN = os.environ["BOT_TOKEN"]
BASE_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET") or secrets.token_urlsafe(24)
DB_PATH = os.environ.get("DB_PATH", "santa.db")
WEBHOOK_PATH = f"/telegram/{WEBHOOK_SECRET}"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("santa")


def db():
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("""CREATE TABLE IF NOT EXISTS games (
        id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, owner INTEGER,
        title TEXT, budget TEXT, date TEXT, status TEXT DEFAULT 'open')""")
    con.execute("""CREATE TABLE IF NOT EXISTS members (
        game_id INTEGER, user_id INTEGER, name TEXT, wish TEXT DEFAULT '',
        PRIMARY KEY(game_id,user_id))""")
    con.execute("""CREATE TABLE IF NOT EXISTS draws (
        game_id INTEGER, giver INTEGER, receiver INTEGER,
        PRIMARY KEY(game_id,giver))""")
    con.commit()
    return con


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 Создать розыгрыш", callback_data="create")],
        [InlineKeyboardButton("👥 Мои розыгрыши", callback_data="mine"),
         InlineKeyboardButton("📜 Правила", callback_data="rules")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args and context.args[0].startswith("join_"):
        code = context.args[0][5:]
        con = db()
        game = con.execute("SELECT id,title,status FROM games WHERE code=?", (code,)).fetchone()
        con.close()
        if not game or game[2] != "open":
            await update.message.reply_text("Игра не найдена или регистрация уже закрыта.")
            return
        context.user_data["join_game"] = game[0]
        await update.message.reply_text(
            f"🎄 Игра: {game[1]}\nНапиши имя, под которым тебя увидят участники."
        )
        return
    await update.message.reply_text(
        "🎅 Добро пожаловать в Santa Secret NG!\n\n"
        "Создавай розыгрыши, приглашай друзей и проводи тайную жеребьёвку.",
        reply_markup=main_menu(),
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Используй кнопки меню. Для участия открой ссылку-приглашение от организатора."
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = (update.message.text or "").strip()

    if context.user_data.get("await_title"):
        context.user_data.pop("await_title", None)
        context.user_data["new_title"] = text[:80] or "Тайный Санта"
        context.user_data["step"] = "budget"
        await update.message.reply_text("Укажи бюджет подарка (например, 20 €) или напиши «неважно».")
        return

    if "join_game" in context.user_data:
        gid = context.user_data.pop("join_game")
        con = db()
        game = con.execute("SELECT status FROM games WHERE id=?", (gid,)).fetchone()
        if game and game[0] == "open":
            con.execute(
                "INSERT INTO members(game_id,user_id,name) VALUES(?,?,?) "
                "ON CONFLICT(game_id,user_id) DO UPDATE SET name=excluded.name",
                (gid, uid, text[:80] or update.effective_user.full_name[:80]),
            )
            con.commit()
            reply = "🎁 Ты участвуешь! Организатор сообщит, когда состоится жеребьёвка."
        else:
            reply = "Регистрация в эту игру уже закрыта."
        con.close()
        await update.message.reply_text(reply, reply_markup=main_menu())
        return

    if "wish_game" in context.user_data:
        gid = context.user_data.pop("wish_game")
        con = db()
        con.execute("UPDATE members SET wish=? WHERE game_id=? AND user_id=?", (text[:500], gid, uid))
        con.commit()
        con.close()
        await update.message.reply_text("Пожелание сохранено 🎄", reply_markup=main_menu())
        return

    step = context.user_data.get("step")
    if step == "budget":
        context.user_data["budget"] = text[:40]
        context.user_data["step"] = "date"
        await update.message.reply_text("Укажи дату обмена подарками или напиши «пока неизвестно».")
        return

    if step == "date":
        title = context.user_data.pop("new_title", "Тайный Санта")
        budget = context.user_data.pop("budget", "неважно")
        date = text[:40]
        code = secrets.token_hex(4)
        con = db()
        cur = con.execute(
            "INSERT INTO games(code,owner,title,budget,date) VALUES(?,?,?,?,?)",
            (code, uid, title, budget, date),
        )
        gid = cur.lastrowid
        con.execute("INSERT INTO members(game_id,user_id,name) VALUES(?,?,?)",
                    (gid, uid, update.effective_user.full_name[:80]))
        con.commit()
        con.close()
        context.user_data.pop("step", None)
        link = f"https://t.me/{context.bot.username}?start=join_{code}"
        await update.message.reply_text(
            f"🎄 Розыгрыш создан!\n\nНазвание: {title}\nБюджет: {budget}\nДата: {date}\n\n"
            f"Ссылка для друзей:\n{link}\n\nКогда все присоединятся, открой «Мои розыгрыши».",
            reply_markup=main_menu(),
        )
        return

    await update.message.reply_text("Выбери действие в меню 👇", reply_markup=main_menu())


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if q.data == "create":
        context.user_data.clear()
        context.user_data["await_title"] = True
        await q.message.reply_text("Как назовём розыгрыш?")

    elif q.data == "mine":
        con = db()
        rows = con.execute(
            "SELECT id,title,budget,date,code,status FROM games WHERE owner=? ORDER BY id DESC", (uid,)
        ).fetchall()
        if not rows:
            con.close()
            await q.message.reply_text("У тебя пока нет розыгрышей.", reply_markup=main_menu())
            return
        counts = {r[0]: con.execute("SELECT COUNT(*) FROM members WHERE game_id=?", (r[0],)).fetchone()[0]
                  for r in rows}
        con.close()
        for gid, title, budget, date, code, status in rows:
            kb = [
                [InlineKeyboardButton("🔗 Ссылка", callback_data=f"link:{gid}")],
                [InlineKeyboardButton("🎲 Провести жеребьёвку", callback_data=f"draw:{gid}")],
                [InlineKeyboardButton("✍️ Моё пожелание", callback_data=f"wish:{gid}")],
            ]
            await q.message.reply_text(
                f"🎁 {title}\nУчастников: {counts[gid]}\nБюджет: {budget}\nДата: {date}\nСтатус: {status}",
                reply_markup=InlineKeyboardMarkup(kb),
            )

    elif q.data == "rules":
        await q.message.reply_text(
            "1. Создай игру.\n2. Отправь друзьям ссылку.\n3. Каждый участник должен открыть бота и нажать Start.\n"
            "4. Когда все записались, запусти жеребьёвку.\n\nРезультат приходит каждому в личные сообщения."
        )

    elif q.data.startswith("link:"):
        gid = int(q.data.split(":")[1])
        con = db()
        row = con.execute("SELECT code,owner FROM games WHERE id=?", (gid,)).fetchone()
        con.close()
        if row and row[1] == uid:
            await q.message.reply_text(f"https://t.me/{context.bot.username}?start=join_{row[0]}")

    elif q.data.startswith("wish:"):
        gid = int(q.data.split(":")[1])
        con = db()
        member = con.execute("SELECT 1 FROM members WHERE game_id=? AND user_id=?", (gid, uid)).fetchone()
        con.close()
        if member:
            context.user_data["wish_game"] = gid
            await q.message.reply_text("Напиши, что тебе хотелось бы получить в подарок.")
        else:
            await q.message.reply_text("Ты не участвуешь в этой игре.")

    elif q.data.startswith("draw:"):
        gid = int(q.data.split(":")[1])
        con = db()
        game = con.execute("SELECT owner,title,budget,date,status FROM games WHERE id=?", (gid,)).fetchone()
        members = con.execute("SELECT user_id,name,wish FROM members WHERE game_id=?", (gid,)).fetchall()
        if not game or game[0] != uid:
            con.close()
            await q.message.reply_text("Только организатор может провести жеребьёвку.")
            return
        if game[4] != "open":
            con.close()
            await q.message.reply_text("Жеребьёвка уже проводилась.")
            return
        if len(members) < 2:
            con.close()
            await q.message.reply_text("Нужно минимум два участника.")
            return

        receivers = [m[0] for m in members]
        assignment = None
        for _ in range(10000):
            random.shuffle(receivers)
            if all(members[i][0] != receivers[i] for i in range(len(members))):
                assignment = list(receivers)
                break
        if assignment is None:
            con.close()
            await q.message.reply_text("Не удалось составить распределение. Попробуй ещё раз.")
            return

        by_id = {m[0]: m for m in members}
        con.executemany("INSERT INTO draws(game_id,giver,receiver) VALUES(?,?,?)",
                        [(gid, m[0], assignment[i]) for i, m in enumerate(members)])
        con.execute("UPDATE games SET status='drawn' WHERE id=?", (gid,))
        con.commit()
        con.close()

        sent = 0
        for i, member in enumerate(members):
            target = by_id[assignment[i]]
            wish = f"\nПожелание получателя: {target[2]}" if target[2] else ""
            try:
                await context.bot.send_message(
                    member[0],
                    f"🎅 Жеребьёвка состоялась!\n\nТы даришь подарок: {target[1]}\n"
                    f"Игра: {game[1]}\nБюджет: {game[2]}\nДата: {game[3]}{wish}\n\n🤫 Сохрани это в тайне!",
                )
                sent += 1
            except Exception:
                log.exception("Could not send draw result to user %s", member[0])
        await q.message.reply_text(
            f"Жеребьёвка завершена. Личные сообщения отправлены {sent} из {len(members)} участникам.\n"
            "Если кто-то не получил сообщение, попроси его открыть бота и нажать Start."
        )


telegram_app = Application.builder().token(TOKEN).build()
telegram_app.add_handler(CommandHandler("start", start))
telegram_app.add_handler(CommandHandler("help", help_cmd))
telegram_app.add_handler(CallbackQueryHandler(callback))
telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not BASE_URL:
        raise RuntimeError("RENDER_EXTERNAL_URL is missing; deploy this app as a Render Web Service")
    db().close()
    await telegram_app.initialize()
    await telegram_app.start()
    await telegram_app.bot.set_webhook(
        url=f"{BASE_URL}{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET,
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )
    log.info("Santa Secret NG webhook started at %s", BASE_URL)
    try:
        yield
    finally:
        await telegram_app.bot.delete_webhook()
        await telegram_app.stop()
        await telegram_app.shutdown()


app = FastAPI(title="Santa Secret NG", lifespan=lifespan)


@app.get("/")
async def health():
    return {"status": "ok", "service": "Santa Secret NG"}


@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Forbidden")
    data = await request.json()
    update = Update.de_json(data, telegram_app.bot)
    await telegram_app.process_update(update)
    return {"ok": True}
