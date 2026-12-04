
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

TOKEN = os.getenv("BOT_TOKEN")
STICKERS_PER_PACK = 5


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك في Adham Sticker Converter 🎨\n\n"
        "ابعت رابط Sticker Pack من تيليجرام.\n"
        "هحوّل الاستيكرات المتحركة إلى GIF وأبعتلك كل 5 استيكرات في ZIP.\n"
        "تقدر كمان تبعت ملف .wastickers لفحص تركيبته ❤️"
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

    output = io.BytesIO()
    canvas.save(output, format="PNG", optimize=True)

    return output.getvalue()


def convert_to_gif(source, target, max_duration=None):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    for fps in (15, 12, 10):
        for colors in (128, 96, 64):

            command = [
                ffmpeg,
                "-y",
                "-i", str(source),
            ]

            if max_duration:
                command += ["-t", str(max_duration)]

            filter_graph = (
                f"[0:v]fps={fps},"
                "scale=512:512:force_original_aspect_ratio=decrease:"
                "flags=lanczos,"
                "pad=512:512:(ow-iw)/2:(oh-ih)/2:color=0x00000000,"
                "split[s0][s1];"
                f"[s0]palettegen=max_colors={colors}:"
                "reserve_transparent=1[p];"
                "[s1][p]paletteuse=dither=bayer:"
                "bayer_scale=3:alpha_threshold=128[out]"
            )

            command += [
                "-filter_complex", filter_graph,
                "-map", "[out]",
                "-loop", "0",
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

            if len(result) <= 8 * 1024 * 1024:
                return result

    raise ValueError("GIF conversion failed or file is too large")


def convert_tgs(data):
    with tempfile.TemporaryDirectory() as folder:

        source = Path(folder) / "sticker.tgs"
        intermediate = Path(folder) / "sticker.webp"
        target = Path(folder) / "sticker.gif"

        source.write_bytes(data)

        animation = Animation()
        animation.load_tgs(str(source))

        animation.save_webp(
            str(intermediate),
            fps=min(animation.fps or 30, 30),
            quality=75,
            method=6
        )

        return convert_to_gif(intermediate, target)


def convert_video(data):
    with tempfile.TemporaryDirectory() as folder:

        source = Path(folder) / "sticker.webm"
        target = Path(folder) / "sticker.gif"

        source.write_bytes(data)

        return convert_to_gif(
            source,
            target,
            max_duration=3
        )


def convert_sticker(data, sticker):

    if sticker.is_video:
        return convert_video(data), "gif"

    if sticker.is_animated:
        return convert_tgs(data), "gif"

    return convert_static(data), "png"


def create_zip(stickers):

    zip_buffer = io.BytesIO()

    with zipfile.ZipFile(
        zip_buffer,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:

        for number, (sticker_data, extension) in enumerate(
            stickers,
            start=1
        ):
            archive.writestr(
                f"sticker_{number:03}.{extension}",
                sticker_data
            )

    zip_buffer.seek(0)
    return zip_buffer


async def inspect_wastickers(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    document = update.message.document

    if not document.file_name or not document.file_name.lower().endswith(
        ".wastickers"
    ):
        await update.message.reply_text(
            "ابعت ملف بصيغة .wastickers فقط."
        )
        return

    await update.message.reply_text(
        "جاري فحص ملف Sticker Maker... ⏳"
    )

    try:
        file = await context.bot.get_file(document.file_id)

        data = io.BytesIO()
        await file.download_to_memory(out=data)

        raw = data.getvalue()

        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:

                entries = archive.infolist()

                report = [
                    "تم فتح الملف بنجاح! ✅",
                    f"حجم الملف: {len(raw)} bytes",
                    f"عدد الملفات الداخلية: {len(entries)}",
                    "",
                    "أول 25 ملف:"
                ]

                for item in entries[:25]:
                    report.append(
                        f"{item.filename} — {item.file_size} bytes"
                    )

                await update.message.reply_text(
                    "\n".join(report)
                )

        except zipfile.BadZipFile:

            await update.message.reply_text(
                "الملف ليس ZIP عاديًا.\n"
                f"الحجم: {len(raw)} bytes\n"
                f"أول 20 byte: {raw[:20].hex()}"
            )

    except Exception:
        logging.exception("Wastickers inspection failed")

        await update.message.reply_text(
            "حصل خطأ أثناء فحص الملف."
        )


async def handle_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    link = update.message.text.strip()

    match = re.search(
        r"t\.me/addstickers/([A-Za-z0-9_]+)",
        link
    )

    if not match:
        await update.message.reply_text(
            "ابعت رابط Sticker Pack صحيح."
        )
        return

    pack_name = match.group(1)

    await update.message.reply_text(
        "جاري فحص الباك وتحميل الاستيكرات... ⏳"
    )

    try:
        sticker_set = await context.bot.get_sticker_set(pack_name)

        stickers = sticker_set.stickers
        total = len(stickers)

        await update.message.reply_text(
            f"لقيت الباك: {sticker_set.title}\n"
            f"عدد الاستيكرات: {total}\n\n"
            "بدأ تحويل الاستيكرات إلى GIF ❤️"
        )

        group = []
        converted = 0
        skipped = 0
        pack_count = 0

        for index, sticker in enumerate(stickers, start=1):

            try:
                data = await download_sticker(context, sticker)

                converted_data, extension = convert_sticker(
                    data,
                    sticker
                )

                group.append((converted_data, extension))
                converted += 1

                logging.info(
                    "Converted sticker %s/%s",
                    index,
                    total
                )

            except Exception:
                logging.exception(
                    "Sticker conversion failed: %s",
                    index
                )
                skipped += 1
                continue

            if len(group) == STICKERS_PER_PACK:

                pack_count += 1
                zip_buffer = create_zip(group)

                await update.message.reply_document(
                    document=zip_buffer,
                    filename=f"Adham_Stickers_{pack_count}.zip",
                    caption=(
                        f"المجموعة رقم {pack_count} 🎨\n"
                        f"عدد الاستيكرات: {len(group)}\n"
                        "استيكرات GIF متحركة ❤️"
                    )
                )

                logging.info(
                    "Pack %s sent successfully",
                    pack_count
                )

                group = []

        if group:

            pack_count += 1
            zip_buffer = create_zip(group)

            await update.message.reply_document(
                document=zip_buffer,
                filename=f"Adham_Stickers_{pack_count}.zip",
                caption=(
                    f"المجموعة رقم {pack_count} 🎨\n"
                    f"عدد الاستيكرات: {len(group)}\n"
                    "آخر مجموعة ❤️"
                )
            )

        if converted == 0:
            await update.message.reply_text(
                "ملقتش استيكرات قابلة للتحويل في الباك."
            )
            return

        await update.message.reply_text(
            "تم الانتهاء من الباك بالكامل! 🎉\n\n"
            f"إجمالي الاستيكرات المحولة: {converted}\n"
            f"عدد ملفات ZIP المرسلة: {pack_count}\n"
            f"الاستيكرات التي تم تخطيها: {skipped}\n\n"
            "شكراً لاستخدام Adham Sticker Converter ❤️"
        )

    except Exception:
        logging.exception("Sticker pack error")

        await update.message.reply_text(
            "حصل خطأ أثناء معالجة الباك.\n"
            "راجع سجل التشغيل وحاول مرة تانية."
        )


def main():

    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing")

    app = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    app.add_handler(CommandHandler("start", start))

    app.add_handler(
        MessageHandler(
            filters.Document.ALL,
            inspect_wastickers
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_link
        )
    )

    app.run_polling()


if __name__ == "__main__":
    main()
