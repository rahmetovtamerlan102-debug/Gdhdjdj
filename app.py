import asyncio
import logging
import os
from typing import List, Optional

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

# ===================================================================
# 1. НАСТРОЙКИ
# ===================================================================
BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("Не задана переменная окружения BOT_TOKEN")

# Основной источник (может возвращать неполный список)
API_SERVERS_URL = "http://api.blackrussia.online/servers.json"

# Резервный источник — полный servers.json из официального лаунчера
FALLBACK_SERVERS_URL = (
    "https://www.dropbox.com/scl/fi/xytagzccuaklmndghzpuc/servers.json"
    "?rlkey=tvv4col8neg8u1bgur7wfqblx&st=nf2u3fet&dl=1"
)

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# ===================================================================
# 2. ИМПОРТЫ ИЗ BLACKRUSSIA-BYPASS (для /online)
# ===================================================================
# ⚠️ Работает только если модули bypass лежат рядом с app.py:
# скопируйте содержимое https://github.com/sahiro01/blackrussia-bypass
# в папку проекта (br_side/, core/, relay/ и т.д.)
try:
    from relay.relay import Relay
    from br_side.packets import build_chat_packet
    from br_side.parsers import parse_chat_message
    BYPASS_AVAILABLE = True
except ImportError:
    BYPASS_AVAILABLE = False
    logging.warning("Модули blackrussia-bypass не найдены. /online будет недоступен.")

# ===================================================================
# 3. ПОЛУЧЕНИЕ ВСЕХ СЕРВЕРОВ (два источника)
# ===================================================================
async def fetch_servers(session: aiohttp.ClientSession) -> Optional[List[dict]]:
    """Пытается получить полный список серверов из двух источников."""
    headers = {"User-Agent": "Dalvik/2.1.0 (Linux; U; Android 9; RMX3551 Build/PQ3A.190705.003)"}

    # 1. Основной API
    try:
        async with session.get(API_SERVERS_URL, headers=headers, timeout=15) as resp:
            if resp.status == 200:
                servers = await resp.json()
                logging.info(f"Основной API вернул {len(servers)} серверов")
                if len(servers) >= 90:
                    return servers
                logging.warning(
                    f"Основной API вернул только {len(servers)} серверов, "
                    f"пробуем резервный источник…"
                )
    except Exception as e:
        logging.error(f"Ошибка основного API: {e}")

    # 2. Резервный источник
    try:
        async with session.get(FALLBACK_SERVERS_URL, headers=headers, timeout=20) as resp:
            if resp.status == 200:
                servers = await resp.json()
                logging.info(f"Резервный источник вернул {len(servers)} серверов")
                return servers
            logging.warning(f"Резервный источник вернул статус {resp.status}")
    except Exception as e:
        logging.error(f"Ошибка резервного источника: {e}")

    return None

# ===================================================================
# 4. РАБОЧИЙ /online ЧЕРЕЗ BLACKRUSSIA-BYPASS
# ===================================================================
class BlackRussiaRelayClient:
    """Обёртка над relay из blackrussia-bypass для отправки команд чата."""
    def __init__(self):
        self.relay: Optional[Relay] = None
        self.connected = False
        self.server_ip = "80.66.82.130"   # пример: GROZNY
        self.server_port = 5125

    async def connect(self):
        if not BYPASS_AVAILABLE:
            return False
        try:
            self.relay = Relay(self.server_ip, self.server_port)
            await self.relay.connect()
            self.connected = True
            logging.info(f"Relay подключён к {self.server_ip}:{self.server_port}")
            return True
        except Exception as e:
            logging.error(f"Ошибка подключения relay: {e}")
            self.connected = False
            return False

    async def send_chat_command(self, command: str) -> bool:
        if not self.connected or not self.relay:
            return False
        try:
            packet = build_chat_packet(command)
            await self.relay.send_to_server(packet)
            logging.info(f"Отправлена команда: {command}")
            return True
        except Exception as e:
            logging.error(f"Ошибка отправки команды: {e}")
            return False

    async def read_chat_response(self, timeout: float = 5.0) -> Optional[str]:
        if not self.connected or not self.relay:
            return None
        try:
            raw_packet = await self.relay.receive_from_server(timeout=timeout)
            if raw_packet:
                return parse_chat_message(raw_packet)
        except Exception as e:
            logging.error(f"Ошибка чтения ответа: {e}")
        return None

relay_client = BlackRussiaRelayClient()

async def check_player_online(nickname: str) -> str:
    if not BYPASS_AVAILABLE:
        return ("⚠️ Модули blackrussia-bypass не установлены. "
                "Скопируйте репозиторий в папку проекта, чтобы /online заработал.")

    if not relay_client.connected:
        if not await relay_client.connect():
            return "❌ Не удалось подключиться к серверу через relay. Проверьте IP/порт."

    if not await relay_client.send_chat_command(f"/id {nickname}"):
        return "❌ Не удалось отправить команду на сервер."

    response_text = await relay_client.read_chat_response(timeout=5.0)
    if not response_text:
        return f"❓ Сервер не ответил на запрос о статусе **{nickname}**."

    low = response_text.lower()
    if nickname.lower() in low and "id" in low:
        return f"✅ Игрок **{nickname}** находится в сети.\nОтвет: `{response_text}`"
    elif "не найден" in low or "not found" in low:
        return f"❌ Игрок **{nickname}** не найден (вероятно, не в сети)."
    else:
        return f"❓ Неоднозначный ответ сервера: `{response_text}`"

# ===================================================================
# 5. ХЭНДЛЕРЫ КОМАНД
# ===================================================================
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Бот мониторинга Black Russia.\n"
        "/servers — онлайн всех серверов (100 шт.)\n"
        "/queue <сервер> — очередь (требуется доработка bypass)\n"
        "/online <ник> — статус игрока (работает через bypass)"
    )

@dp.message(Command("servers"))
async def cmd_servers(message: Message):
    async with aiohttp.ClientSession() as session:
        servers = await fetch_servers(session)
    if not servers:
        await message.answer("❌ Не удалось получить полный список серверов. Попробуйте позже.")
        return

    try:
        servers_sorted = sorted(
            servers, key=lambda s: int(s.get("online", 0)), reverse=True
        )
    except (ValueError, TypeError):
        servers_sorted = servers

    lines = [f"📊 **Онлайн на всех серверах ({len(servers_sorted)} шт.):**\n"]
    for s in servers_sorted:
        name = s.get("name", "Unknown")
        online = s.get("online", "?")
        maxonline = s.get("maxonline", "?")
        lines.append(f"• **{name}** — {online} / {maxonline}")

    full_text = "\n".join(lines)
    # Разбиваем на части (лимит Telegram — 4096 символов)
    for i in range(0, len(full_text), 4000):
        await message.answer(full_text[i:i+4000], parse_mode="Markdown")

@dp.message(Command("queue"))
async def cmd_queue(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите сервер: `/queue RED`", parse_mode="Markdown")
        return
    await message.answer(
        f"**{args[1]}**\nℹ️ Очередь пока недоступна: требуется анализ пакетов подключения.",
        parse_mode="Markdown"
    )

@dp.message(Command("online"))
async def cmd_online(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Укажите ник: `/online Nickname`", parse_mode="Markdown")
        return
    status = await check_player_online(args[1])
    await message.answer(status, parse_mode="Markdown")

# ===================================================================
# 6. ЗАПУСК (Web Service для Render)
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

    if BYPASS_AVAILABLE:
        await relay_client.connect()

    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
