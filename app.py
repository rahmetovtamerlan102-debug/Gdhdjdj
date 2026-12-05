import asyncio
import logging
import os
from typing import List, Optional

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message
from sampquery import SAMPQuery_Client  # pip install sampquery

# ===================================================================
# 1. НАСТРОЙКИ
# ===================================================================
BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("Не задана переменная окружения BOT_TOKEN")

API_SERVERS_URL = "http://api.blackrussia.online/servers.json"
FALLBACK_SERVERS_URL = (
    "https://www.dropbox.com/scl/fi/xytagzccuaklmndghzpuc/servers.json"
    "?rlkey=tvv4col8neg8u1bgur7wfqblx&st=nf2u3fet&dl=1"
)

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# ===================================================================
# 2. ПОЛУЧЕНИЕ СПИСКА СЕРВЕРОВ (БЕЗ x2)
# ===================================================================
async def fetch_servers(session: aiohttp.ClientSession) -> Optional[List[dict]]:
    headers = {"User-Agent": "Dalvik/2.1.0 (Linux; U; Android 9; RMX3551 Build/PQ3A.190705.003)"}
    try:
        async with session.get(API_SERVERS_URL, headers=headers, timeout=15) as resp:
            if resp.status == 200:
                servers = await resp.json()
                if len(servers) >= 90:
                    return servers
    except Exception as e:
        logging.error(f"Ошибка основного API: {e}")

    try:
        async with session.get(FALLBACK_SERVERS_URL, headers=headers, timeout=20) as resp:
            if resp.status == 200:
                return await resp.json()
    except Exception as e:
        logging.error(f"Ошибка резервного источника: {e}")

    return None

# ===================================================================
# 3. РАБОЧИЙ /online ЧЕРЕЗ SA:MP QUERY
# ===================================================================
async def check_player_online(nickname: str, server_ip: str, server_port: int) -> str:
    """Проверяет статус игрока, запрашивая список всех игроков с сервера."""
    try:
        # Подключаемся к серверу по SA:MP-протоколу
        server = SAMPQuery_Client(ip=server_ip, port=server_port)
        # Получаем список всех игроков
        players = await server.players()
        
        # Ищем ник в списке (без учёта регистра)
        for player in players.players:
            if player.name.lower() == nickname.lower():
                return f"✅ Игрок **{nickname}** находится в сети."
        
        return f"❌ Игрок **{nickname}** не найден (вероятно, не в сети)."
    
    except Exception as e:
        logging.error(f"Ошибка SA:MP Query для {server_ip}:{server_port}: {e}")
        return f"⚠️ Не удалось подключиться к серверу для проверки игрока (ошибка: {e})."

# ===================================================================
# 4. ХЭНДЛЕРЫ
# ===================================================================
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Бот мониторинга Black Russia.\n"
        "/servers — онлайн всех серверов\n"
        "/online <IP:порт> <ник> — проверить статус игрока\n"
        "Пример: `/online 80.66.82.130:5125 angel_bossov`"
    )

@dp.message(Command("servers"))
async def cmd_servers(message: Message):
    async with aiohttp.ClientSession() as session:
        servers = await fetch_servers(session)

    if not servers:
        await message.answer("❌ Не удалось получить список серверов. Попробуйте позже.")
        return

    try:
        servers_sorted = sorted(servers, key=lambda s: int(s.get("id", 0)))
    except (ValueError, TypeError):
        servers_sorted = servers

    lines = ["Онлайн серверов:\n"]
    total_online = 0

    for s in servers_sorted:
        server_id = s.get("id", "?")
        name = str(s.get("name", "Unknown")).upper()
        online = int(s.get("online", 0))
        maxonline = s.get("maxonline", "?")
        total_online += online
        lines.append(f"{server_id}. {name}: {online}/{maxonline}")

    lines.append(f"\nОбщий онлайн: {total_online}")

    full_text = "\n".join(lines)
    for i in range(0, len(full_text), 4000):
        await message.answer(f"```\n{full_text[i:i+4000]}\n```", parse_mode="Markdown")

@dp.message(Command("online"))
async def cmd_online(message: Message):
    args = message.text.split(maxsplit=2)
    if len(args) < 3:
        await message.answer(
            "Укажите IP:порт сервера и ник игрока.\n"
            "Пример: `/online 80.66.82.130:5125 angel_bossov`",
            parse_mode="Markdown"
        )
        return

    address = args[1]
    nickname = args[2]

    try:
        host, port_str = address.split(":")
        port = int(port_str)
    except ValueError:
        await message.answer("❌ Неверный формат адреса. Используйте `IP:порт`.", parse_mode="Markdown")
        return

    status = await check_player_online(nickname, host, port)
    await message.answer(status, parse_mode="Markdown")

# ===================================================================
# 5. ЗАПУСК
# ===================================================================
async def health_check(request):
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
