import asyncio
import logging
import os
from typing import List, Optional

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from sampquery import SAMPQuery_Client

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
# 2. ПОЛУЧЕНИЕ СПИСКА СЕРВЕРОВ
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
# 3. ГЕНЕРАЦИЯ КЛАВИАТУРЫ С СЕРВЕРАМИ
# ===================================================================
async def get_servers_keyboard(nickname: str, page: int = 0):
    async with aiohttp.ClientSession() as session:
        servers = await fetch_servers(session)
    
    if not servers:
        return None
    
    try:
        servers_sorted = sorted(servers, key=lambda s: int(s.get("id", 0)))
    except (ValueError, TypeError):
        servers_sorted = servers

    # Разбиваем по 30 серверов на страницу (по 3 кнопки в ряд)
    page_size = 30
    start_idx = page * page_size
    end_idx = start_idx + page_size
    page_servers = servers_sorted[start_idx:end_idx]
    
    if not page_servers and page > 0:
        page = 0
        page_servers = servers_sorted[0:page_size]

    keyboard = []
    row = []
    for s in page_servers:
        server_id = s.get("id")
        name = str(s.get("name", "Unknown")).upper()
        
        # В callback_data прячем ID сервера и ник игрока
        btn = InlineKeyboardButton(
            text=name,
            callback_data=f"chk:{server_id}:{nickname}"
        )
        row.append(btn)
        if len(row) == 3:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
        
    # Кнопки пагинации (Вперед/Назад)
    nav_row = []
    total_pages = (len(servers_sorted) + page_size - 1) // page_size
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"pg:{page-1}:{nickname}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"pg:{page+1}:{nickname}"))
    
    if nav_row:
        keyboard.append(nav_row)
        
    return InlineKeyboardMarkup(inline_keyboard=keyboard), page, total_pages

# ===================================================================
# 4. РАБОЧИЙ /online ЧЕРЕЗ SA:MP QUERY
# ===================================================================
async def check_player_online(nickname: str, server_ip: str, server_port: int) -> str:
    try:
        server = SAMPQuery_Client(ip=server_ip, port=server_port)
        players = await server.players()
        
        for player in players.players:
            if player.name.lower() == nickname.lower():
                return f"✅ Игрок <b>{nickname}</b> находится в сети."
        
        return f"❌ Игрок <b>{nickname}</b> не найден (вероятно, не в сети)."
    
    except Exception as e:
        logging.error(f"Ошибка SA:MP Query для {server_ip}:{server_port}: {e}")
        return f"⚠️ Не удалось подключиться к серверу (ошибка: {e})."

# ===================================================================
# 5. ХЭНДЛЕРЫ
# ===================================================================
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Бот мониторинга Black Russia.\n"
        "/servers — онлайн всех серверов\n"
        "/online <ник> — проверить статус игрока (выбор сервера кнопками)\n"
        "Пример: <code>/online angel_bossov</code>",
        parse_mode="HTML"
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

    lines = []
    total_online = 0

    for s in servers_sorted:
        server_id = s.get("id", "?")
        name = str(s.get("name", "Unknown")).upper()
        online = int(s.get("online", 0))
        maxonline = s.get("maxonline", "?")
        total_online += online
        lines.append(f"{server_id}. {name}: {online}/{maxonline}")

    chunk_size = 50
    for i in range(0, len(lines), chunk_size):
        chunk = lines[i:i+chunk_size]
        text = "\n".join(chunk)
        await message.answer(f"<blockquote><b>{text}</b></blockquote>", parse_mode="HTML")

    await message.answer(f"<b>Общий онлайн: {total_online}</b>", parse_mode="HTML")

@dp.message(Command("online"))
async def cmd_online(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите ник игрока: <code>/online Nickname</code>", parse_mode="HTML")
        return

    nickname = args[1]
    result = await get_servers_keyboard(nickname, page=0)
    
    if not result:
        await message.answer("❌ Не удалось загрузить список серверов.")
        return
        
    keyboard, page, total_pages = result
    await message.answer(
        f"Выберите сервер, на котором нужно проверить игрока <b>{nickname}</b>:\n"
        f"<i>Страница {page+1} из {total_pages}</i>",
        reply_markup=keyboard,
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("pg:"))
async def process_pagination(callback: types.CallbackQuery):
    _, page_str, nickname = callback.data.split(":", 2)
    page = int(page_str)
    
    result = await get_servers_keyboard(nickname, page=page)
    if not result:
        await callback.answer("❌ Ошибка загрузки серверов.", show_alert=True)
        return
        
    keyboard, page, total_pages = result
    await callback.message.edit_text(
        f"Выберите сервер, на котором нужно проверить игрока <b>{nickname}</b>:\n"
        f"<i>Страница {page+1} из {total_pages}</i>",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("chk:"))
async def process_server_check(callback: types.CallbackQuery):
    _, server_id_str, nickname = callback.data.split(":", 2)
    server_id = int(server_id_str)
    
    await callback.message.edit_text(f"⏳ Проверяем игрока <b>{nickname}</b>...", parse_mode="HTML")
    
    async with aiohttp.ClientSession() as session:
        servers = await fetch_servers(session)
        
    if not servers:
        await callback.message.edit_text("❌ Не удалось загрузить данные о серверах.")
        return
        
    target_server = next((s for s in servers if int(s.get("id", 0)) == server_id), None)
    
    if not target_server:
        await callback.message.edit_text("❌ Сервер не найден в базе.")
        return
        
    ip = target_server.get("ip")
    port = target_server.get("port")
    
    if not ip or not port:
        await callback.message.edit_text("❌ Не удалось определить IP/порт этого сервера в базе данных.")
        return

    try:
        port = int(port)
    except ValueError:
         await callback.message.edit_text("❌ Неверный формат порта сервера.")
         return
        
    status = await check_player_online(nickname, ip, port)
    
    back_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад к выбору сервера", callback_data=f"pg:0:{nickname}")]
    ])
    
    await callback.message.edit_text(status, reply_markup=back_kb, parse_mode="HTML")
    await callback.answer()

# ===================================================================
# 6. ЗАПУСК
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
