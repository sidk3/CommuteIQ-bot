"""Private chats only. Handlers return a reply and never call Telegram directly."""

import asyncio
import logging
from functools import partial
from html import escape
from time import time

from aiogram import Bot, Dispatcher
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LinkPreviewOptions,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)

from commute.access import Access
from commute.briefings import Briefings
from commute.onboarding import Onboarding, Reply
from commute.routing import RouteCommands
from commute.usage import Blocked, Gateway

POLL = "telegram.getUpdates"
SEND = "telegram.sendMessage"
logger = logging.getLogger(__name__)

COMMANDS = [
    BotCommand(command=name, description=label)
    for name, label in (
        ("home", "Office to home · traffic and directions"),
        ("office", "Home to office · traffic and directions"),
        ("today", "Next scheduled commute today"),
        ("holidays", "Upcoming holidays and briefing preferences"),
        ("settings", "View preferences and briefing times"),
        ("id", "Show my Telegram ID for access"),
        ("pause", "Pause automatic briefings"),
        ("resume", "Resume automatic briefings"),
        ("edit", "Change a preference, e.g. /edit morning"),
        ("cancel", "Cancel a settings change"),
        ("start", "Set up or continue onboarding"),
        ("help", "Show commands and examples"),
    )
]


async def sync_commands(bot: Bot, gateway: Gateway, owner: int | None = None) -> None:
    scope = BotCommandScopeChat(chat_id=owner) if owner else BotCommandScopeAllPrivateChats()
    commands = COMMANDS.copy()
    if owner:
        commands.extend(
            [
                BotCommand(command="usage", description="Check user and shared route budgets"),
                BotCommand(command="approve", description="Grant access with /approve ID"),
                BotCommand(command="revoke", description="Remove access with /revoke ID"),
            ]
        )

    async def matches() -> bool:
        actual = await gateway.call(
            "telegram.getMyCommands", lambda: bot.get_my_commands(scope=scope)
        )
        # Telegram responses carry aiogram's private bot binding. Compare public fields only.
        return [(c.command, c.description) for c in actual] == [
            (c.command, c.description) for c in commands
        ]

    if not await matches():
        await gateway.call(
            "telegram.setMyCommands", lambda: bot.set_my_commands(commands, scope=scope)
        )
        if not await matches():
            raise RuntimeError("Telegram command verification failed")


def route_html(text: str) -> str:
    lines = []
    guide: list[str] = []
    for line in text.splitlines():
        safe = escape(line)
        if line.startswith("› "):
            guide.append(safe)
            continue
        if guide:
            lines.append("<blockquote>" + "\n".join(guide) + "</blockquote>")
            guide.clear()
        if line.startswith(("🛵 ", "🚗 ", "⭐ ", "2. ", "3. ", "4. ")):
            safe = f"<b>{safe}</b>"
        elif " min · " in line:
            duration, _, rest = safe.partition(" · ")
            safe = f"<b>{duration}</b> · {rest}"
        lines.append(safe)
    if guide:
        lines.append("<blockquote>" + "\n".join(guide) + "</blockquote>")
    return "\n".join(lines)


def keyboard(reply: Reply) -> ReplyKeyboardMarkup | ReplyKeyboardRemove | InlineKeyboardMarkup:
    if reply.directions or reply.briefing_id or reply.sources:
        actions = []
        if reply.map_links:
            for title, url in reply.map_links:
                actions.append([InlineKeyboardButton(text=title, url=url)])
        elif reply.directions:
            actions.append(
                [InlineKeyboardButton(text="Open in Google Maps ↗", url=reply.directions)]
            )
        for title, url in reply.sources:
            actions.append([InlineKeyboardButton(text=title, url=url)])
        if reply.briefing_id:
            prefix = f"trip:{reply.briefing_id}:"
            actions.extend(
                [
                    [
                        InlineKeyboardButton(
                            text="Refresh traffic", callback_data=prefix + "refresh"
                        ),
                        InlineKeyboardButton(
                            text="Remind in 10 min", callback_data=prefix + "remind"
                        ),
                    ],
                    [InlineKeyboardButton(text="Settings", callback_data=prefix + "settings")],
                ]
            )
        return InlineKeyboardMarkup(inline_keyboard=actions)
    if reply.location:
        rows = [[KeyboardButton(text="Share current location", request_location=True)]]
    elif reply.choices:
        buttons = [KeyboardButton(text=item) for item in reply.choices]
        rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    else:
        return ReplyKeyboardRemove(remove_keyboard=True)
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, one_time_keyboard=True)


def dispatcher(
    flow: Onboarding,
    routes: RouteCommands | None = None,
    briefings: Briefings | None = None,
    access: Access | None = None,
) -> Dispatcher:
    dp = Dispatcher(disable_fsm=True)

    @dp.message()
    async def handle(message: Message) -> Reply | None:
        sender = message.from_user
        if (
            not sender
            or sender.is_bot
            or message.chat.type != "private"
            or message.chat.id != sender.id
            or message.business_connection_id
        ):
            return None
        parts = (message.text or "").strip().split(maxsplit=1)
        if access:
            command = parts[0].partition("@")[0].lower() if parts else ""
            response = await access.guard(
                sender.id, command, parts[1].strip() if len(parts) > 1 else ""
            )
            if response:
                return response
        if parts and routes:
            command = parts[0].partition("@")[0].lower()
            if command in ("/home", "/office", "/today", "/holidays"):
                return await routes.receive(
                    sender.id, message.message_id, command, parts[1] if len(parts) > 1 else ""
                )
        pin = (message.location.latitude, message.location.longitude) if message.location else None
        return await flow.receive(sender.id, message.message_id, message.text or "", pin)

    @dp.callback_query()
    async def buttons(query: CallbackQuery) -> Reply | None:
        if (
            not briefings
            or not isinstance(query.message, Message)
            or query.message.chat.type != "private"
            or query.message.chat.id != query.from_user.id
        ):
            return None
        parts = (query.data or "").split(":")
        if access and not await access.allowed(query.from_user.id):
            return Reply("Access required.")
        if len(parts) != 3 or parts[0] != "trip" or not parts[1].isdecimal() or len(parts[1]) > 18:
            return None
        return await briefings.action(query.from_user.id, int(parts[1]), parts[2])

    return dp


def simulated_update(identity: int, sequence: int, text: str) -> Update:
    return Update.model_validate(
        {
            "update_id": sequence,
            "message": {
                "message_id": sequence,
                "date": int(time()),
                "chat": {"id": identity, "type": "private"},
                "from": {"id": identity, "is_bot": False, "first_name": "Demo"},
                "text": text,
            },
        }
    )


async def send_reply(bot: Bot, gateway: Gateway, chat_id: int, reply: Reply) -> None:
    async def attempt() -> None:
        await gateway.call(
            SEND,
            lambda: bot.send_message(
                chat_id,
                route_html(reply.text) if reply.directions else reply.text,
                parse_mode="HTML" if reply.directions else None,
                reply_markup=keyboard(reply),
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            ),
        )

    try:
        await attempt()
    except TelegramRetryAfter as exc:
        if exc.retry_after > 30:
            raise
        await asyncio.sleep(exc.retry_after)
        await attempt()


async def process(
    bot: Bot, dp: Dispatcher, gateway: Gateway, update: Update, *, pace: bool = True
) -> None:
    if update.callback_query:
        query = update.callback_query
        try:
            await gateway.call(
                "telegram.answerCallbackQuery", lambda: bot.answer_callback_query(query.id)
            )
        except (TelegramAPIError, TimeoutError, Blocked):
            logger.warning('{"event":"callback_ack_failed"}')
        chat_id = query.from_user.id
    elif update.message:
        chat_id = update.message.chat.id
    else:
        return
    reply = await dp.feed_update(bot, update)
    if isinstance(reply, Reply):
        try:
            await send_reply(bot, gateway, chat_id, reply)
        except (TelegramAPIError, TimeoutError, Blocked):
            logger.warning('{"event":"reply_unconfirmed"}')
        if pace:
            await asyncio.sleep(1)


async def poll(bot: Bot, dp: Dispatcher, gateway: Gateway) -> None:
    offset: int | None = None
    delay = 1
    while True:
        try:
            updates = await gateway.call(
                POLL,
                partial(
                    bot.get_updates,
                    offset=offset,
                    timeout=45,
                    allowed_updates=["message", "callback_query"],
                ),
                timeout=55,
            )
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)
            continue
        except (TelegramNetworkError, TimeoutError):
            logger.warning('{"event":"poll_unavailable"}')
            await asyncio.sleep(delay)
            delay = min(60, delay * 2)
            continue
        except Blocked:
            logger.warning('{"event":"poll_budget_reached"}')
            if gateway.settings.limits.get(POLL) is None:
                return
            await asyncio.sleep(60)
            continue
        delay = 1
        for update in updates:
            await process(bot, dp, gateway, update)
            offset = update.update_id + 1
