
import os
import io
import re
import logging
import zipfile
import tempfile
import subprocess

from pathlib import Path
from PIL import Image, ImageOps
import imageio_ffmpeg
from pylottie_convert import Animation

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
STATIC_LIMIT = 100 * 1024
ANIMATED_LIMIT = 500 * 1024


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك في Adham Sticker Converter 🎨\n\n"
        "ابعت رابط Sticker Pack من تيليجرام.\n"
        "وهجهزلك الاستيكرات في مجموعات تلقائياً ❤️"
    )


async def download_sticker(context, sticker):
    file = await context.bot.get_file(sticker.file_id)
    output = io.BytesIO()
    await file.download_to_memory(out=output)
    return output.getvalue()


def convert_static(data):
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

    for quality in (90, 80, 70, 60, 50, 40, 30):
        output = io.BytesIO()
        canvas.save(
            output,
            format="WEBP",
            quality=quality,
            method=6
        )
        result = output.getvalue()

        if len(result) <= STATIC_LIMIT:
            return result

    raise ValueError("Static sticker exceeds 100 KB")


def convert_tgs(data):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "sticker.tgs"
        target = Path(folder) / "sticker.webp"
        source.write_bytes(data)

        animation = Animation()
        animation.load_tgs(str(source))

        for quality in (75, 60, 45, 30):
            animation.save_webp(
                str(target),
                fps=min(animation.fps or 30, 30),
                quality=quality,
                method=6
            )

            result = target.read_bytes()

            if len(result) <= ANIMATED_LIMIT:
                return result

    raise ValueError("Animated TGS exceeds 500 KB")


def convert_video(data):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "sticker.webm"
        target = Path(folder) / "sticker.webp"
        source.write_bytes(data)

        for fps in (15, 12, 10):
            for quality in (70, 55, 40, 30):
                command = [
                    ffmpeg,
                    "-y",
                    "-i", str(source),
                    "-t", "10",
                    "-an",
                    "-vf",
                    (
                        f"fps={fps},"
                        "scale=512:512:force_original_aspect_ratio=decrease,"
                        "pad=512:512:(ow-iw)/2:(oh-ih)/2:color=0x00000000,"
                        "format=yuva420p"
                    ),
                    "-c:v", "libwebp_anim",
                    "-loop", "0",
                    "-quality", str(quality),
                    "-compression_level", "6",
                    str(target)
                ]

                process = subprocess.run(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE
                )

                if process.returncode != 0 or not target.exists():
                    continue

                result = target.read_bytes()

                if len(result) <= ANIMATED_LIMIT:
                    return result

    raise ValueError("Video sticker exceeds 500 KB or conversion failed")


def convert_sticker(data, sticker):
    if sticker.is_video:
        return convert_video(data)

    if sticker.is_animated:
        return convert_tgs(data)

    return convert_static(data)


async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    link = update.message.text.strip()

    match = re.search(r"t\.me/addstickers/([A-Za-z0-9_]+)", link)

    if not match:
        await update.message.reply_text("ابعت رابط Sticker Pack صحيح.")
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
                data = await download_sticker(context, sticker)
                webp_data = convert_sticker(data, sticker)
                converted.append(webp_data)

                logging.info("Converted sticker %s/%s", index, total)

            except Exception:
                logging.exception("Sticker failed: %s", index)
                skipped += 1

        if not converted:
            await update.message.reply_text(
                "ملقتش استيكرات قابلة للتحويل في الباك."
            )
            return

        pack_count = (
            len(converted) + STICKERS_PER_PACK - 1
        ) // STICKERS_PER_PACK

        await update.message.reply_text(
            f"تم تجهيز {len(converted)} استيكر ❤️\n"
            f"عدد المجموعات: {pack_count}\n"
            "هبدأ أبعتلك الملفات..."
        )

        for pack_index in range(pack_count):
            start_index = pack_index * STICKERS_PER_PACK
            group = converted[
                start_index:start_index + STICKERS_PER_PACK
            ]

            zip_buffer = io.BytesIO()

            with zipfile.ZipFile(
                zip_buffer,
                "w",
                zipfile.ZIP_DEFLATED
            ) as archive:

                for number, sticker_data in enumerate(group, start=1):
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

        await update.message.reply_text(
            "تم الانتهاء! 🎉\n\n"
            f"إجمالي الاستيكرات: {len(converted)}\n"
            f"عدد المجموعات: {pack_count}\n"
            f"الاستيكرات التي تم تخطيها: {skipped}\n\n"
            "فك ضغط الملفات واستخدم صور WebP "
            "من خلال تطبيق Sticker Maker."
        )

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
