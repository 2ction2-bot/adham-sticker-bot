import os
import io
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك في Adham Sticker Converter 🎨\n"
        "ابعت رابط Sticker Pack من تيليجرام."
    )

async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    link = update.message.text.strip()
    if "t.me/addstickers/" not in link:
        await update.message.reply_text("ابعت رابط Sticker Pack صحيح.")
        return

    pack_name = link.split("addstickers/")[-1].split("?")[0]
    await update.message.reply_text("جاري فحص الباك... ⏳")

    try:
        sticker_set = await context.bot.get_sticker_set(pack_name)
        await update.message.reply_text(
            f"لقيت الباك: {sticker_set.title}\n"
            f"عدد الاستيكرات: {len(sticker_set.stickers)}\n"
            "المرحلة الجاية هنضيف التحويل والتحميل."
        )
    except Exception as e:
        logging.exception("Sticker set error")
        await update.message.reply_text("مش قادر أفتح الباك. اتأكد إن الرابط صحيح.")

async def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_link))
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await app.updater.idle()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
