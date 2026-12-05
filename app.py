import asyncio
import logging
import os
import re
from typing import Dict, Optional, List, Tuple

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message

# --- Настройки ---
BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("Не задана переменная окружения BOT_TOKEN")

LIBERTY_URL = "https://libertycity.ru/servers/black-russia/"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


async def fetch_liberty_online(session: aiohttp.ClientSession) -> Optional[List[Tuple[str, str, str]]]:
    """Парсит таблицу серверов с LibertyCity и возвращает список (название, IP, онлайн)."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    try:
        async with session.get(LIBERTY_URL, headers=headers, timeout=15) as resp:
            if resp.status != 200:
                logging.warning(f"LibertyCity вернул статус {resp.status}")
                return None
            html = await resp.text()
    except Exception as e:
        logging.error(f"Ошибка запроса к LibertyCity: {e}")
        return None

    # Ищем строки таблицы: название | IP:порт | онлайн / слоты
    # Пример строки в HTML: <td>GROZNY</td><td>80.66.82.130:5125</td><td>893 / 1 300</td>
    pattern = re.compile(
        r'<td[^>]*>\s*([A-Z0-9\s]+?)\s*</td>\s*'
        r'<td[^>]*>\s*(\d+\.\d+\.\d+\.\d+:\d+)\s*</td>\s*'
        r'<td[^>]*>\s*([\d\s]+/[\d\s]+)\s*</td>',
        re.IGNORECASE | re.DOTALL
    )
    matches = pattern.findall(html)

    if not matches:
        logging.warning("Не удалось найти строки серверов в HTML LibertyCity")
        return None

    servers = []
    for name, ip, online_str in matches:
        name = name.strip()
        online_str = " ".join(online_str.split())  # нормализуем пробелы
        servers.append((name, ip, online_str))
    return servers


async def get_queue_info(server_name: str) -> Optional[str]:
    """ЗАГЛУШКА. Очередь передаётся внутри зашифрованных пакетов."""
    return ("ℹ️ Информация об очереди недоступна через публичные источники. "
            "Для её получения требуется эмуляция игрового клиента и перехват "
            "сетевых пакетов (например, на основе проекта blackrussia-bypass).")


async def check_player_online(nickname: str) -> str:
    """ЗАГЛУШКА. Статус игрока можно узнать только через команду /id на сервере."""
    return (f"ℹ️ Проверка статуса «{nickname}» недоступна через публичные API. "
            f"Внутри игры это делается командой /id {nickname}, но бот не может "
            f"отправлять игровые команды без эмуляции клиента.")


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Я бот для мониторинга Black Russia.\n"
        "Доступные команды:\n"
        "/servers — показать онлайн на серверах (работает через LibertyCity)\n"
        "/queue <сервер> — узнать очередь (требуется эмуляция клиента)\n"
        "/online <ник> — проверить статус игрока (требуется эмуляция клиента)"
    )


@dp.message(Command("servers"))
async def cmd_servers(message: Message):
    async with aiohttp.ClientSession() as session:
        servers = await fetch_liberty_online(session)
    if not servers:
        await message.answer("❌ Не удалось получить данные с LibertyCity. Попробуйте позже.")
        return

    # Показываем первые 15 серверов, чтобы сообщение не было слишком длинным
    lines = ["📊 **Онлайн на серверах Black Russia (LibertyCity):**\n"]
    for name, ip, online in servers[:15]:
        lines.append(f"• **{name}** (`{ip}`) — {online}")
    lines.append(f"\n… всего серверов: {len(servers)}. Данные обновляются на LibertyCity.")
    await message.answer("\n".join(lines), parse_mode="Markdown")


@dp.message(Command("queue"))
async def cmd_queue(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите название сервера: `/queue GROZNY`", parse_mode="Markdown")
        return
    queue_info = await get_queue_info(args[1])
    await message.answer(f"**{args[1]}**\n{queue_info}", parse_mode="Markdown")


@dp.message(Command("online"))
async def cmd_online(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите ник: `/online Nickname`", parse_mode="Markdown")
        return
    status = await check_player_online(args[1])
    await message.answer(status)


async def health_check(request):
    """Эндпоинт для Render."""
    return web.Response(text="Bot is running!")


async def main():
    port = int(os.environ.get("PORT", 8080))
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info(f"Web server started on port {port}")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
