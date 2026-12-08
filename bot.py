import os
import sqlite3
import random
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

TOKEN = os.environ["BOT_TOKEN"]
DB_PATH = os.environ.get("DB_PATH", "santa.db")
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("santa")

def db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS games (
        id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, owner INTEGER,
        title TEXT, budget TEXT, date TEXT, status TEXT DEFAULT 'open')""")
    con.execute("""CREATE TABLE IF NOT EXISTS members (
        game_id INTEGER, user_id INTEGER, name TEXT, wish TEXT DEFAULT '',
        PRIMARY KEY(game_id,user_id))""")
    con.execute("""CREATE TABLE IF NOT EXISTS exclusions (
        game_id INTEGER, giver INTEGER, receiver INTEGER,
        PRIMARY KEY(game_id,giver,receiver))""")
    con.execute("""CREATE TABLE IF NOT EXISTS draws (
        game_id INTEGER, giver INTEGER, receiver INTEGER,
        PRIMARY KEY(game_id,giver))""")
    return con

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 Создать розыгрыш", callback_data="create")],
        [InlineKeyboardButton("👥 Мои розыгрыши", callback_data="mine"),
         InlineKeyboardButton("📜 Правила", callback_data="rules")]
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args and context.args[0].startswith("join_"):
        code = context.args[0][5:]
        con=db()
        game=con.execute("SELECT id,title,status FROM games WHERE code=?",(code,)).fetchone()
        if not game or game[2] != "open":
            con.close()
            await update.message.reply_text("Игра не найдена или регистрация уже закрыта.")
            return
        context.user_data["join_game"]=game[0]
        await update.message.reply_text(
            f"🎄 Игра: {game[1]}\nНапиши имя, под которым тебя увидят участники."
        )
        con.close()
        return
    await update.message.reply_text(
        "🎅 Добро пожаловать в Santa Secret NG!\n\n"
        "Создавай розыгрыши, приглашай друзей и проводи тайную жеребьёвку.",
        reply_markup=main_menu()
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Используй кнопки меню. Для участия открой ссылку-приглашение от организатора.")

async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid=update.effective_user.id
    text=(update.message.text or "").strip()
    if "join_game" in context.user_data:
        gid=context.user_data.pop("join_game")
        con=db()
        game=con.execute("SELECT status FROM games WHERE id=?",(gid,)).fetchone()
        if game and game[0]=="open":
            con.execute("INSERT OR REPLACE INTO members(game_id,user_id,name) VALUES(?,?,?)",(gid,uid,text[:80]))
            con.commit()
            await update.message.reply_text("🎁 Ты участвуешь! Организатор сообщит, когда состоится жеребьёвка.", reply_markup=main_menu())
        else:
            await update.message.reply_text("Регистрация в эту игру уже закрыта.")
        con.close()
    elif "wish_game" in context.user_data:
        gid=context.user_data.pop("wish_game")
        con=db()
        con.execute("UPDATE members SET wish=? WHERE game_id=? AND user_id=?",(text[:500],gid,uid))
        con.commit(); con.close()
        await update.message.reply_text("Пожелание сохранено 🎄",reply_markup=main_menu())
    elif "new_title" in context.user_data:
        context.user_data["new_title"]=text[:80]
        await update.message.reply_text("Укажи бюджет подарка (например, 20 €) или напиши «неважно».")
        context.user_data["step"]="budget"
    elif context.user_data.get("step")=="budget":
        context.user_data["budget"]=text[:40]
        context.user_data["step"]="date"
        await update.message.reply_text("Укажи дату обмена подарками или напиши «пока неизвестно».")
    elif context.user_data.get("step")=="date":
        title=context.user_data.pop("new_title")
        budget=context.user_data.pop("budget")
        date=text[:40]
        code=os.urandom(4).hex()
        con=db()
        cur=con.execute("INSERT INTO games(code,owner,title,budget,date) VALUES(?,?,?,?,?)",
                        (code,uid,title,budget,date))
        gid=cur.lastrowid
        con.execute("INSERT INTO members(game_id,user_id,name) VALUES(?,?,?)",
                    (gid,uid,update.effective_user.full_name[:80]))
        con.commit(); con.close()
        context.user_data.pop("step",None)
        link=f"https://t.me/{context.bot.username}?start=join_{code}"
        await update.message.reply_text(
            f"🎄 Розыгрыш создан!\n\nНазвание: {title}\nБюджет: {budget}\nДата: {date}\n\n"
            f"Ссылка для друзей:\n{link}\n\nКогда все присоединятся, открой «Мои розыгрыши».",
            reply_markup=main_menu()
        )
    else:
        await update.message.reply_text("Выбери действие в меню 👇",reply_markup=main_menu())

async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query
    await q.answer()
    uid=q.from_user.id
    if q.data=="create":
        context.user_data.clear()
        context.user_data["step"]="title"
        await q.message.reply_text("Как назовём розыгрыш?")
        # text handler's first step
        context.user_data["await_title"]=True
    elif q.data=="mine":
        con=db()
        rows=con.execute("SELECT id,title,budget,date,code,status FROM games WHERE owner=? ORDER BY id DESC",(uid,)).fetchall()
        con.close()
        if not rows:
            await q.message.reply_text("У тебя пока нет розыгрышей.",reply_markup=main_menu()); return
        for gid,title,budget,date,code,status in rows:
            con=db()
            count=con.execute("SELECT COUNT(*) FROM members WHERE game_id=?",(gid,)).fetchone()[0]
            con.close()
            kb=[[InlineKeyboardButton("🔗 Ссылка",callback_data=f"link:{gid}")],
                [InlineKeyboardButton("🎲 Провести жеребьёвку",callback_data=f"draw:{gid}")],
                [InlineKeyboardButton("✍️ Моё пожелание",callback_data=f"wish:{gid}")]]
            await q.message.reply_text(
                f"🎁 {title}\nУчастников: {count}\nБюджет: {budget}\nДата: {date}\nСтатус: {status}",
                reply_markup=InlineKeyboardMarkup(kb))
    elif q.data=="rules":
        await q.message.reply_text("1. Создай игру.\n2. Отправь друзьям ссылку.\n3. Каждый участник должен открыть бота и нажать Start.\n4. Когда все записались, запусти жеребьёвку.\n\nРезультат приходит каждому в личные сообщения.")
    elif q.data.startswith("link:"):
        gid=int(q.data.split(":")[1])
        con=db(); row=con.execute("SELECT code,owner FROM games WHERE id=?",(gid,)).fetchone(); con.close()
        if row and row[1]==uid:
            await q.message.reply_text(f"https://t.me/{context.bot.username}?start=join_{row[0]}")
    elif q.data.startswith("wish:"):
        gid=int(q.data.split(":")[1])
        con=db()
        member=con.execute("SELECT 1 FROM members WHERE game_id=? AND user_id=?",(gid,uid)).fetchone()
        con.close()
        if member:
            context.user_data["wish_game"]=gid
            await q.message.reply_text("Напиши, что тебе хотелось бы получить в подарок.")
        else: await q.message.reply_text("Ты не участвуешь в этой игре.")
    elif q.data.startswith("draw:"):
        gid=int(q.data.split(":")[1])
        con=db()
        game=con.execute("SELECT owner,title,budget,date,status FROM games WHERE id=?",(gid,)).fetchone()
        members=con.execute("SELECT user_id,name,wish FROM members WHERE game_id=?",(gid,)).fetchall()
        if not game or game[0]!=uid:
            con.close(); await q.message.reply_text("Только организатор может провести жеребьёвку."); return
        if game[4]!="open":
            con.close(); await q.message.reply_text("Жеребьёвка уже проводилась."); return
        if len(members)<2:
            con.close(); await q.message.reply_text("Нужно минимум два участника."); return
        # Find a valid derangement; exclusions can be added in a future enhancement.
        receivers=[m[0] for m in members]
        assignment=None
        for _ in range(10000):
            random.shuffle(receivers)
            if all(members[i][0]!=receivers[i] for i in range(len(members))):
                assignment=list(receivers); break
        if assignment is None:
            con.close(); await q.message.reply_text("Не удалось составить распределение. Попробуй ещё раз."); return
        by_id={m[0]:m for m in members}
        con.executemany("INSERT INTO draws(game_id,giver,receiver) VALUES(?,?,?)",
                        [(gid,m[0],assignment[i]) for i,m in enumerate(members)])
        con.execute("UPDATE games SET status='drawn' WHERE id=?",(gid,))
        con.commit(); con.close()
        sent=0
        for m in members:
            target=by_id[assignment[members.index(m)]]
            wish=f"\nПожелание получателя: {target[2]}" if target[2] else ""
            try:
                await context.bot.send_message(m[0],
                    f"🎅 Жеребьёвка состоялась!\n\nТы даришь подарок: {target[1]}\n"
                    f"Игра: {game[1]}\nБюджет: {game[2]}\nДата: {game[3]}{wish}\n\n🤫 Сохрани это в тайне!")
                sent+=1
            except Exception:
                pass
        await q.message.reply_text(
            f"Жеребьёвка завершена. Личные сообщения отправлены {sent} из {len(members)} участникам.\n"
            "Если кто-то не получил сообщение, попроси его открыть бота и нажать Start до следующего розыгрыша."
        )

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.pop("await_title",False):
        context.user_data["new_title"]=(update.message.text or "Тайный Санта")[:80]
        context.user_data["step"]="budget"
        await update.message.reply_text("Укажи бюджет подарка (например, 20 €) или напиши «неважно».")
        return
    await text_message(update,context)

def main():
    app=Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("help",help_cmd))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,handle_text))
    log.info("Santa Secret NG started")
    app.run_polling(drop_pending_updates=True)

if __name__=="__main__":
    main()
