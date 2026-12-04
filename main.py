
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

# عدد الاستيكرات داخل كل ملف
STICKERS_PER_PACK = 20

# اسم صاحب الباك
PACK_AUTHOR = "Adham"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك في Adham Sticker Converter 🎨\n\n"
        "ابعت رابط Sticker Pack من تيليجرام.\n"
        "هحوّل الاستيكرات وأجهزها في ملفات WASTICKERS "
        "جاهزة للتجربة على Sticker Maker Studio ❤️\n\n"
        "وتقدر تبعت ملف .wastickers لفحص تركيبته."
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

    canvas.save(
        output,
        format="PNG",
        optimize=True
    )

    return output.getvalue()


def convert_video_to_webp(source, target):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    command = [
        ffmpeg,
        "-y",
        "-i", str(source),
        "-t", "3",
        "-vf",
        "fps=15,scale=512:512:"
        "force_original_aspect_ratio=decrease:"
        "flags=lanczos,"
        "pad=512:512:(ow-iw)/2:(oh-ih)/2:color=0x00000000",
        "-an",
        "-c:v", "libwebp_anim",
        "-lossless", "0",
        "-q:v", "75",
        "-compression_level", "6",
        "-loop", "0",
        str(target)
    ]

    process = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )

    if process.returncode != 0 or not target.exists():
        raise ValueError(
            process.stderr.decode(
                errors="ignore"
            )[-1500:]
        )

    result = target.read_bytes()

    if not result.startswith(b"RIFF") or b"WEBP" not in result[:16]:
        raise ValueError("Invalid WEBP output")

    if len(result) > 8 * 1024 * 1024:
        raise ValueError("WEBP sticker is too large")

    return result


def convert_video(data):
    with tempfile.TemporaryDirectory() as folder:

        source = Path(folder) / "sticker.webm"
        target = Path(folder) / "sticker.webp"

        source.write_bytes(data)

        return convert_video_to_webp(
            source,
            target
        )


def convert_tgs(data):
    with tempfile.TemporaryDirectory() as folder:

        source = Path(folder) / "sticker.tgs"
        target = Path(folder) / "sticker.webp"

        source.write_bytes(data)

        animation = Animation()
        animation.load_tgs(str(source))

        animation.save_webp(
            str(target),
            fps=min(animation.fps or 30, 30),
            quality=75,
            method=6
        )

        if not target.exists():
            raise ValueError("TGS conversion failed")

        result = target.read_bytes()

        if not result.startswith(b"RIFF") or b"WEBP" not in result[:16]:
            raise ValueError("Invalid animated WEBP")

        if len(result) > 8 * 1024 * 1024:
            raise ValueError("WEBP sticker is too large")

        return result


def convert_sticker(data, sticker):

    if sticker.is_video:
        return convert_video(data), "webp"

    if sticker.is_animated:
        return convert_tgs(data), "webp"

    return convert_static(data), "png"


def create_wastickers(stickers, title, author):
    output = io.BytesIO()

    with zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        # بيانات الباك
        archive.writestr(
            "title.txt",
            title.encode("utf-8")
        )

        archive.writestr(
            "author.txt",
            author.encode("utf-8")
        )

        # الاستيكرات تبدأ من 0
        for number, (sticker_data, extension) in enumerate(stickers):
            archive.writestr(
                f"{number}.{extension}",
                sticker_data
            )

    output.seek(0)
    return output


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

        with zipfile.ZipFile(io.BytesIO(raw)) as archive:

            entries = archive.infolist()

            report = [
                "تم فتح الملف بنجاح! ✅",
                f"حجم الملف: {len(raw)} bytes",
                f"عدد الملفات الداخلية: {len(entries)}",
                "",
                "الملفات الداخلية:"
            ]

            for item in entries[:30]:
                report.append(
                    f"{item.filename} — {item.file_size} bytes"
                )

            await update.message.reply_text(
                "\n".join(report)
            )

            # عرض محتوى بيانات الباك
            for name in ("title.txt", "author.txt"):
                if name in archive.namelist():
                    value = archive.read(name).decode(
                        "utf-8",
                        errors="replace"
                    )
                    await update.message.reply_text(
                        f"{name}:\n{value}"
                    )

    except zipfile.BadZipFile:
        await update.message.reply_text(
            "الملف ليس ZIP صالحًا."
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
        sticker_set = await context.bot.get_sticker_set(
            pack_name
        )

        stickers = sticker_set.stickers
        total = len(stickers)

        await update.message.reply_text(
            f"لقيت الباك: {sticker_set.title}\n"
            f"عدد الاستيكرات: {total}\n\n"
            "بدأ تحويل الاستيكرات إلى WEBP وPNG ❤️"
        )

        group = []
        converted = 0
        skipped = 0
        pack_count = 0

        for index, sticker in enumerate(stickers, start=1):

            try:
                data = await download_sticker(
                    context,
                    sticker
                )

                converted_data, extension = convert_sticker(
                    data,
                    sticker
                )

                group.append(
                    (converted_data, extension)
                )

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

            if len(group) >= STICKERS_PER_PACK:

                pack_count += 1

                wastickers = create_wastickers(
                    group,
                    f"{sticker_set.title} {pack_count}",
                    PACK_AUTHOR
                )

                await update.message.reply_document(
                    document=wastickers,
                    filename=f"Adham_Stickers_{pack_count}.wastickers",
                    caption=(
                        f"ملف الاستيكرات رقم {pack_count} 🎨\n"
                        f"عدد الاستيكرات: {len(group)}\n"
                        "صيغة WASTICKERS ❤️"
                    )
                )

                logging.info(
                    "WASTICKERS pack %s sent",
                    pack_count
                )

                group = []

        if group:

            pack_count += 1

            wastickers = create_wastickers(
                group,
                f"{sticker_set.title} {pack_count}",
                PACK_AUTHOR
            )

            await update.message.reply_document(
                document=wastickers,
                filename=f"Adham_Stickers_{pack_count}.wastickers",
                caption=(
                    f"آخر ملف رقم {pack_count} 🎨\n"
                    f"عدد الاستيكرات: {len(group)}\n"
                    "صيغة WASTICKERS ❤️"
                )
            )

        if converted == 0:
            await update.message.reply_text(
                "ملقتش استيكرات قابلة للتحويل في الباك."
            )
            return

        await update.message.reply_text(
            "تم الانتهاء من تحويل الباك! 🎉\n\n"
            f"إجمالي الاستيكرات المحولة: {converted}\n"
            f"عدد ملفات WASTICKERS: {pack_count}\n"
            f"الاستيكرات التي تم تخطيها: {skipped}\n\n"
            "جرب استيراد أول ملف في Sticker Maker Studio "
            "وقولي النتيجة ❤️"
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

    app.add_handler(
        CommandHandler("start", start)
    )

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
