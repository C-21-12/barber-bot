# backup.py
# Резервна копія бази: бот робить знімок SQLite-файлу і надсилає його адмінам у Telegram.
# На Railway Hobby вбудованих бекапів volume немає, тож копія в чаті — найпростіший варіант.

import asyncio
import logging
import os
import sqlite3
import tempfile

from aiogram import Bot
from aiogram.types import FSInputFile

from config import DB_PATH
from utils import now

logger = logging.getLogger(__name__)


def _snapshot(dest_path: str):
    """Консистентна копія бази через вбудований backup API SQLite.
    Просто скопіювати файл не можна: у режимі WAL частина свіжих даних
    лежить в окремому файлі -wal, і копія вийшла б неповною."""
    src = sqlite3.connect(DB_PATH, timeout=15)
    dst = sqlite3.connect(dest_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _counts(path: str) -> tuple[int, int]:
    conn = sqlite3.connect(path)
    try:
        clients = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        bookings = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        return clients, bookings
    finally:
        conn.close()


async def send_backup(bot: Bot, chat_ids: list[int], reason: str = "") -> int:
    """Робить знімок бази і надсилає його кожному з chat_ids.
    Повертає, скільком адмінам вдалося надіслати."""
    stamp = now().strftime("%Y-%m-%d_%H-%M")
    filename = f"barber_bot_{stamp}.db"
    tmp_dir = tempfile.mkdtemp(prefix="barber_backup_")
    tmp_path = os.path.join(tmp_dir, filename)

    sent = 0
    try:
        await asyncio.to_thread(_snapshot, tmp_path)
        clients, bookings = await asyncio.to_thread(_counts, tmp_path)
        size_kb = os.path.getsize(tmp_path) / 1024

        caption = (
            f"📦 <b>Бекап бази</b> {reason}\n"
            f"{now().strftime('%d.%m.%Y %H:%M')}\n"
            f"Клієнтів: {clients}, записів: {bookings}, розмір: {size_kb:.0f} КБ\n\n"
            "Збережи цей файл. Щоб відновити — заміни ним файл бази на сервері."
        )
        for chat_id in chat_ids:
            try:
                await bot.send_document(
                    chat_id, FSInputFile(tmp_path, filename=filename), caption=caption
                )
                sent += 1
            except Exception as e:
                logger.warning("Не вдалось надіслати бекап %s: %s", chat_id, e)
    except Exception:
        logger.exception("Не вдалось зробити бекап бази")
        for chat_id in chat_ids:
            try:
                await bot.send_message(chat_id, "⚠️ Не вдалось зробити бекап бази. Подивись логи на Railway.")
            except Exception:
                pass
    finally:
        try:
            os.remove(tmp_path)
            os.rmdir(tmp_dir)
        except OSError:
            pass

    logger.info("Бекап %s надіслано адмінам: %s/%s", filename, sent, len(chat_ids))
    return sent
