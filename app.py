import asyncio
import logging
import os
from typing import List, Optional

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("Не задана переменная окружения BOT_TOKEN")

API_SERVERS_URL = "http://api.blackrussia.online/servers.json"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- РАБОЧАЯ ЧАСТЬ: онлайн через официальное API ---
async def fetch_servers(session: aiohttp.ClientSession) -> Optional[List[dict]]:
    headers = {"User-Agent": "Dalvik/2.1.0 (Linux; U; Android 9; RMX3551 Build/PQ3A.190705.003)"}
    try:
        async with session.get(API_SERVERS_URL, headers=headers, timeout=15) as resp:
            if resp.status != 200:
                logging.warning(f"API вернуло статус {resp.status}")
                return None
            return await resp.json()
    except Exception as e:
        logging.error(f"Ошибка API: {e}")
        return None

# --- КАРКАС: интеграция с blackrussia-bypass ---
# ВНИМАНИЕ: этот код требует, чтобы рядом с app.py лежали модули из
# https://github.com/sahiro01/blackrussia-bypass
# (br_side/packets.py, br_side/parsers.py, core/bitstream.py и т.д.)
#
# В реальном bypass формирование пакета выглядит примерно так
# (фрагменты из открытых дампов, показывают структуру):
#
# fields = {1: 33, 2: {1: int(Uid), 2: "ME", 3: 1, 4: 1, ...}}
# packet = GeneRaTePk(CrEaTe_ProTo(fields).hex(), '0515', K, V)
#
# Где K и V — ключи шифрования, которые генерируются динамически
# при подключении. Без работающего relay-соединения их не получить.

async def check_player_online_via_bypass(nickname: str, relay) -> str:
    """
    Отправляет /id через активное соединение blackrussia-bypass
    и парсит ответ. Требует реального объекта relay из bypass.
    """
    try:
        # Эти функции нужно взять из br_side/packets.py и br_side/parsers.py
        # command_packet = build_chat_packet(f"/id {nickname}")
        # await relay.send_to_server(command_packet)
        #
        # response = await relay.receive_from_server(timeout=5)
        # for pkt in response:
        #     text = parse_chat_message(pkt)
        #     if nickname in text and "ID" in text:
        #         return f"✅ {nickname} в сети"
        return f"❌ Не удалось подтвердить статус {nickname} (relay не подключён)."
    except Exception as e:
        return f"⚠️ Ошибка: {e}"

async def get_queue_info_via_bypass(server_name: str, relay) -> str:
    """
    Позиция в очереди приходит в пакетах, которые сервер отдаёт
    ДО авторизации, сразу после подключения. Нужно перехватить
    этот пакет и найти в нём поле queue_position.
    """
    return "ℹ️ Для очереди нужен перехват пакетов подключения (в разработке)."

# --- Хэндлеры ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Бот мониторинга Black Russia.\n"
        "/servers — онлайн (работает)\n"
        "/queue <сервер> — очередь (требуется bypass)\n"
        "/online <ник> — статус игрока (требуется bypass)"
    )

@dp.message(Command("servers"))
async def cmd_servers(message: Message):
    async with aiohttp.ClientSession() as session:
        servers = await fetch_servers(session)
    if not servers:
        await message.answer("❌ API недоступно. Попробуйте позже.")
        return
    try:
        servers_sorted = sorted(servers, key=lambda s: int(s.get("online", 0)), reverse=True)
    except (ValueError, TypeError):
        servers_sorted = servers
    lines = ["📊 **Онлайн (официальное API):**\n"]
    for s in servers_sorted[:20]:
        name = s.get("name", "Unknown")
        lines.append(f"• **{name}** — {s.get('online', '?')} / {s.get('maxonline', '?')}")
    await message.answer("\n".join(lines), parse_mode="Markdown")

@dp.message(Command("queue"))
async def cmd_queue(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите сервер: `/queue RED`", parse_mode="Markdown")
        return
    # relay = ... # здесь должен быть ваш объект relay из bypass
    info = await get_queue_info_via_bypass(args[1], relay=None)
    await message.answer(f"**{args[1]}**\n{info}", parse_mode="Markdown")

@dp.message(Command("online"))
async def cmd_online(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите ник: `/online Nickname`", parse_mode="Markdown")
        return
    # relay = ... # здесь должен быть ваш объект relay из bypass
    status = await check_player_online_via_bypass(args[1], relay=None)
    await message.answer(status)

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
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
