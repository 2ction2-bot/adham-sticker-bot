
import os
import io
import re
import logging
import zipfile

from PIL import Image, ImageOps
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN")

STICKERS_PER_PACK = 20
MAX_STICKER_SIZE = 100 * 1024


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك في Adham Sticker Converter 🎨\n\n"
        "ابعت رابط Sticker Pack من تيليجرام.\n"
        "وهجهزلك الاستيكرات في مجموعات تلقائياً ❤️"
    )


def convert_sticker(data):
    image = Image.open(io.BytesIO(data)).convert("RGBA")

    image = ImageOps.contain(
        image,
        (512, 512),
        method=Image.Resampling.LANCZOS
    )

    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))

    x = (512 - image.width) // 2
    y = (512 - image.height) // 2

    canvas.alpha_composite(image, (x, y))

    for quality in (90, 80, 70, 60, 50, 40, 30, 25):
        output = io.BytesIO()

        canvas.save(
            output,
            format="WEBP",
            quality=quality,
            method=6
        )

        if output.tell() <= MAX_STICKER_SIZE:
            return output.getvalue()

    return output.getvalue()


async def download_sticker(context, sticker):
    file = await context.bot.get_file(sticker.file_id)
    output = io.BytesIO()
    await file.download_to_memory(out=output)
    return output.getvalue()


async def handle_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    link = update.message.text.strip()

    match = re.search(r"t\.me/addstickers/([A-Za-z0-9_]+)", link)

    if not match:
        await update.message.reply_text(
            "ابعت رابط Sticker Pack صحيح."
        )
        return

    pack_name = match.group(1)

    await update.message.reply_text(
        "جاري تحميل الاستيكرات وتجهيزها... ⏳"
    )

    try:
        sticker_set = await context.bot.get_sticker_set(pack_name)

        stickers = sticker_set.stickers
        total = len(stickers)

        await update.message.reply_text(
            f"لقيت الباك: {sticker_set.title}\n"
            f"عدد الاستيكرات: {total}\n\n"
            "جاري التحويل والتقسيم ❤️"
        )

        converted = []
        skipped = 0

        for index, sticker in enumerate(stickers, start=1):
            try:
                if sticker.is_animated or sticker.is_video:
                    skipped += 1
                    continue

                data = await download_sticker(context, sticker)
                webp_data = convert_sticker(data)

                converted.append(webp_data)

            except Exception:
                logging.exception(
                    "Sticker conversion failed: %s", index
                )
                skipped += 1

        if not converted:
            await update.message.reply_text(
                "ملقتش استيكرات ثابتة قابلة للتحويل."
            )
            return

        pack_count = (
            len(converted) + STICKERS_PER_PACK - 1
        ) // STICKERS_PER_PACK

        await update.message.reply_text(
            f"تم تجهيز {len(converted)} استيكر ❤️\n"
            f"عدد المجموعات: {pack_count}\n"
            "هبدأ أبعتلك المجموعات..."
        )

        for pack_index in range(pack_count):
            start_index = pack_index * STICKERS_PER_PACK
            end_index = min(
                start_index + STICKERS_PER_PACK,
                len(converted)
            )

            group = converted[start_index:end_index]

            zip_buffer = io.BytesIO()

            with zipfile.ZipFile(
                zip_buffer,
                "w",
                zipfile.ZIP_DEFLATED
            ) as archive:

                for number, sticker_data in enumerate(
                    group,
                    start=1
                ):
                    archive.writestr(
                        f"sticker_{number:03}.webp",
                        sticker_data
                    )

            zip_buffer.seek(0)

            await update.message.reply_document(
                document=zip_buffer,
                filename=f"Adham_Stickers_{pack_index + 1}.zip",
                caption=(
                    f"المجموعة {pack_index + 1} من {pack_count}\n"
                    f"عدد الاستيكرات: {len(group)} 🎨"
                )
            )

        message = (
            "تم الانتهاء بنجاح! 🎉\n\n"
            f"إجمالي الاستيكرات: {len(converted)}\n"
            f"عدد المجموعات: {pack_count}\n"
            f"تم تخطي: {skipped}\n\n"
            "فك ضغط الملفات واستخدم صور WebP "
            "لإضافتها من خلال تطبيق Sticker Maker."
        )

        await update.message.reply_text(message)

    except Exception:
        logging.exception("Sticker pack error")
        await update.message.reply_text(
            "حصل خطأ أثناء معالجة الباك. حاول مرة تانية."
        )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_link
        )
    )

    app.run_polling()


if __name__ == "__main__":
    main()



