# -*- coding: utf-8 -*-
"""Бот «W-Coin» для сообщества ВКонтакте: монетка, ставки, баланс, переводы.

Запуск:  python bot.py
Переменные окружения: VK_TOKEN, VK_GROUP_ID (обязательные), остальные — см. README.
"""

from __future__ import annotations

import json
import logging
import os
import random
import signal
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional

import requests

from game import (
    AUTODELETE_SECONDS,
    COIN_SPIN_DELAY_SECONDS,
    GAME_TTL_SECONDS,
    KIND_HEADS,
    KIND_TAILS,
    PENDING_TTL_SECONDS,
    SIDES,
    SIDE_TITLES,
    STAKES,
    day_msk,
    extract_screen_name,
    flip_coin,
    is_admin_command,
    is_profile_command,
    parse_amount,
    parse_balance_command,
    parse_global_top_command,
    parse_top_command,
    parse_topup_command,
    parse_transfer_command,
    parse_user_ref,
    parse_writeoff_command,
    week_start_day,
)
from keyboards import (
    again_keyboard,
    admin_back_keyboard,
    admin_chats_keyboard,
    admin_games_keyboard,
    admin_menu_keyboard,
    admin_panel_button,
    admin_user_keyboard,
    ca_admins_keyboard,
    ca_back_keyboard,
    ca_balance_keyboard,
    ca_chat_list_keyboard,
    ca_menu_keyboard,
    custom_stake_keyboard,
    dumps as keyboard_dumps,
    invite_keyboard,
    join_keyboard,
    members_keyboard,
    profile_keyboard,
    sides_keyboard,
    stakes_keyboard,
    transfer_methods_keyboard,
)
from storage import Storage
from texts import (
    ADMIN_AMOUNT_BAD,
    ADMIN_GAME_UNAVAILABLE,
    ADMIN_GAMES_EMPTY,
    ADMIN_MENU_TEXT,
    ADMIN_NO_ACCESS,
    ADMIN_PEER_BAD,
    ADMIN_PEER_PROMPT,
    ADMIN_SUB_INSUFFICIENT,
    ADMIN_USER_BAD,
    ADMIN_USER_PROMPT,
    ALREADY_OPEN_GAME,
    BTN_NOT_YOURS,
    BTN_OUTDATED,
    COIN_SPIN_TEXT_1,
    COIN_SPIN_TEXT_2,
    DIALOG_HINT,
    FALLBACK_NAME,
    GAME_EXPIRED,
    GAME_UNAVAILABLE,
    INSUFFICIENT,
    SELF_JOIN,
    GLOBAL_TOP_CHAT_ONLY_TEXT,
    TOP_CHAT_ONLY_TEXT,
    TOP_CHAT_TITLE,
    TOP_EMPTY_CHAT,
    TRANSFER_BAD_AMOUNT,
    TRANSFER_CHOOSE_METHOD,
    TRANSFER_MEMBERS_PROMPT,
    TRANSFER_MEMBERS_UNAVAILABLE,
    TRANSFER_MENTION_PROMPT,
    TRANSFER_NO_MEMBERS,
    TRANSFER_REPLY_PROMPT,
    TRANSFER_SELF,
    WELCOME_HINT,
    CA_ADMINS_EMPTY,
    CA_AMOUNT_BAD,
    CA_CHANCE_BAD,
    CA_CHAT_LIST,
    CA_DM_HINT_SNACK,
    CA_NO_ACCESS,
    CA_OPENED_SNACK,
    CA_OWNER_ONLY,
    CA_SUB_INSUFFICIENT,
    CA_TARGET_NOT_ADMIN,
    CA_USER_BAD,
    CA_USER_PROMPT,
    TOPUP_BAD_TARGET,
    TOPUP_NO_REPLY,
    WRITEOFF_BAD_TARGET,
    WRITEOFF_NO_REPLY,
    admin_amount_prompt,
    admin_balance_text,
    admin_chats_prompt,
    admin_done_text,
    admin_game_cancelled_text,
    admin_user_card_text,
    bet_prompt,
    bonus_text,
    bot_lose_text,
    bot_win_text,
    ca_admins_text,
    ca_amount_prompt,
    ca_balance_done,
    ca_balance_menu,
    ca_balance_notice,
    ca_chance_done,
    ca_chance_notice,
    ca_chance_prompt,
    ca_delegate_notice,
    ca_edge_notice,
    ca_grant_done,
    ca_menu_text,
    ca_revoke_done,
    custom_stake_error,
    custom_stake_invalid,
    custom_stake_prompt,
    game_cancelled_text,
    game_created_text,
    game_result_text,
    global_top_text,
    profile_text,
    side_prompt,
    top_line,
    topup_done_text,
    transfer_amount_prompt,
    writeoff_done_text,
    writeoff_insufficient_text,
    transfer_ok_text,
    transfer_reply_no_target,
    user_mention,
)
from vk_client import VkApiError, VkClient

logger = logging.getLogger('wcoin')

BASE_DIR = Path(__file__).resolve().parent

# Ошибки VK API, при которых продолжать опрос бессмысленно (неверный ключ/права).
FATAL_API_CODES = {5, 15, 27}
NAME_CACHE_TTL_SECONDS = 24 * 3600
# Личные действия сценария: реагировать должны только у владельца кнопки (payload['o']).
PERSONAL_ACTIONS = frozenset({'play', 'stakes', 'stake', 'custom', 'side',
                              'transfer', 'trm', 'trto'})
# Админ-панель беседы.
PANEL_ROLES_TTL_SECONDS = 300  # кэш ролей участников беседы (is_owner/is_admin)
CA_CHAT_LIST_PAGE_SIZE = 4     # бесед на страницу списка
CA_ADMINS_PAGE_SIZE = 6        # админов беседы на страницу списка
# Жёсткий лимит ВК: в inline-клавиатуре не больше 10 кнопок (ошибка 911).
MAX_INLINE_BUTTONS = 10


class ConfigError(Exception):
    pass


class FatalBotError(Exception):
    pass


@dataclass
class Config:
    token: str
    group_id: int
    data_dir: Path
    db_path: Path
    api_version: str = '5.199'
    poll_wait: int = 25
    log_level: str = 'INFO'
    admin_ids: tuple[int, ...] = ()
    autodelete_seconds: int = AUTODELETE_SECONDS


def _read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def load_config(env: Optional[Mapping[str, str]] = None,
                base_dir: Optional[Path] = None) -> Config:
    base = Path(base_dir) if base_dir else BASE_DIR
    dotenv = _read_dotenv(base / '.env')

    def get(*names: str) -> Optional[str]:
        for name in names:
            if env is not None and env.get(name):
                return env[name]
            if dotenv.get(name):
                return dotenv[name]
            val = os.environ.get(name)
            if val:
                return val
        return None

    token = get('VK_TOKEN', 'BOT_TOKEN', 'VK_GROUP_TOKEN', 'VK_ACCESS_TOKEN', 'TOKEN', 'API_TOKEN')
    if not token:
        raise ConfigError('Не задан ключ доступа VK (VK_TOKEN).')
    group_raw = get('VK_GROUP_ID', 'GROUP_ID')
    if not group_raw or not str(group_raw).strip().isdigit():
        raise ConfigError('Не задан числовой ID сообщества (VK_GROUP_ID).')
    group_id = int(str(group_raw).strip())

    data_raw = get('DATA_DIR')
    if data_raw:
        data_dir = Path(data_raw)
    elif Path('/app/data').is_dir():
        data_dir = Path('/app/data')
    else:
        data_dir = base / 'data'
    db_raw = get('WCOIN_DB_PATH')
    db_path = Path(db_raw) if db_raw else data_dir / 'wcoin.sqlite3'

    admins_raw = get('ADMIN_IDS') or ''
    admin_ids = tuple(int(x) for x in admins_raw.replace(';', ',').split(',') if x.strip().isdigit())

    wait_raw = get('VK_LONG_POLL_WAIT') or '25'
    try:
        poll_wait = max(1, min(90, int(wait_raw)))
    except ValueError:
        poll_wait = 25

    ad_raw = get('WCOIN_AUTODELETE_SECONDS') or str(AUTODELETE_SECONDS)
    try:
        autodelete_seconds = max(0, min(86400, int(ad_raw)))
    except ValueError:
        autodelete_seconds = AUTODELETE_SECONDS

    return Config(
        token=str(token),
        group_id=group_id,
        data_dir=data_dir,
        db_path=db_path,
        api_version=get('VK_API_VERSION') or '5.199',
        poll_wait=poll_wait,
        log_level=get('LOG_LEVEL') or 'INFO',
        admin_ids=admin_ids,
        autodelete_seconds=autodelete_seconds,
    )


def load_photos(base_dir: Optional[Path] = None) -> dict[str, str]:
    base = Path(base_dir) if base_dir else BASE_DIR
    path = base / 'assets' / 'vk_photos.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if v}
    except (OSError, ValueError):
        pass
    return {}


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, bool) or value is None:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_payload(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}
    return {}


def _extract_message_id(response: Any) -> Optional[int]:
    if isinstance(response, bool):
        return None
    if isinstance(response, int):
        # В беседах с обычным peer_id ВК возвращает 0; для бесед шлём через peer_ids
        # и получаем список объектов с conversation_message_id.
        return response or None
    if isinstance(response, list) and response:
        first = response[0]
        if isinstance(first, dict):
            value = _to_int(first.get('conversation_message_id'))
            if value <= 0:
                value = _to_int(first.get('message_id'))
            return value or None
        return first if isinstance(first, int) and first > 0 else None
    if isinstance(response, dict):
        mid = (response.get('conversation_message_id')
               or response.get('message_id') or response.get('id'))
        value = _to_int(mid)
        return value or None
    return None


class WCoinBot:
    def __init__(self, vk, storage: Storage, config: Config,
                 clock=time.time, rng=None, sleep=time.sleep,
                 photos: Optional[dict[str, str]] = None):
        self.vk = vk
        self.storage = storage
        self.config = config
        self.clock = clock
        self.rng = rng if rng is not None else random
        self.sleep = sleep
        self.photos = dict(photos or {})
        self._pending: dict[tuple[int, int], dict] = {}
        # peer_id -> (время получения, {user_id: 'owner'|'admin'|'member'})
        self._roles_cache: dict[int, tuple[int, dict[int, str]]] = {}

    # --- разбор событий ---

    def handle_update(self, update: dict) -> None:
        if not isinstance(update, dict):
            return
        utype = update.get('type')
        obj = update.get('object')
        if utype == 'message_new':
            self.handle_message_new(obj)
        elif utype == 'message_event' and isinstance(obj, dict):
            self.handle_message_event(obj)

    def handle_message_new(self, obj: Any) -> None:
        message = obj.get('message') if isinstance(obj, dict) and isinstance(obj.get('message'), dict) else obj
        if not isinstance(message, dict):
            return
        if _to_int(message.get('out')) == 1:
            return
        peer_id = _to_int(message.get('peer_id'))
        from_id = _to_int(message.get('from_id'))
        if peer_id <= 0 or from_id <= 0:
            return
        text = str(message.get('text') or '')
        logger.info('Входящее сообщение (%s): peer=%s user=%s text=%r',
                    'беседа' if peer_id >= 2_000_000_000 else 'ЛС',
                    peer_id, from_id, text[:100])
        if peer_id >= 2_000_000_000:
            self._handle_chat_message(peer_id, from_id, text, message)
        else:
            self._handle_dialog_message(peer_id, from_id, text, message)

    def _handle_dialog_message(self, peer_id: int, from_id: int, text: str,
                               message: Optional[dict] = None) -> None:
        now = int(self.clock())
        if is_admin_command(text):
            self._open_admin_entry(peer_id, from_id, now)
            return
        if from_id in self.config.admin_ids and self._handle_admin_pending(
                peer_id, from_id, text, now):
            return
        if self._handle_chat_panel_pending(peer_id, from_id, text, now):
            return
        # В личном диалоге под каждым ответом — кнопка «Добавить бота в беседу»
        # (open_link на мини-приложение ВК «Добавить в чат»), как в «Чилиметре».
        if parse_global_top_command(text):
            reply = GLOBAL_TOP_CHAT_ONLY_TEXT
        elif parse_top_command(text) is not None:
            reply = TOP_CHAT_ONLY_TEXT
        elif is_profile_command(text) or parse_transfer_command(text) is not None:
            reply = DIALOG_HINT
        else:
            reply = WELCOME_HINT
        self._send(peer_id, reply,
                   keyboard=keyboard_dumps(invite_keyboard(self.config.group_id)))

    # --- беседа ---

    def _handle_chat_message(self, peer_id: int, user_id: int, text: str,
                             message: dict) -> None:
        now = int(self.clock())
        self.storage.touch_chat(peer_id, now)
        self._expire_games(now)
        if is_profile_command(text):
            self.send_profile(peer_id, user_id)
            return
        if parse_global_top_command(text):
            self._send_top(peer_id, 'global', now, user_id)
            return
        top_kind = parse_top_command(text)
        if top_kind is not None:
            self._send_top(peer_id, top_kind, now, user_id)
            return
        balance_target = parse_balance_command(text)
        if balance_target is not None:
            if user_id in self.config.admin_ids:
                name = self._display_name(balance_target, now)
                self._send_temp(peer_id, admin_balance_text(
                    user_mention(balance_target, name),
                    self.storage.get_balance(peer_id, balance_target),
                    self.storage.get_earned(peer_id, balance_target, day_msk(now)),
                ), now=now, user_id=user_id)
            return
        parsed = parse_transfer_command(text)
        if parsed is not None:
            self._do_transfer(peer_id, user_id, parsed[0], parsed[1], now,
                              cmid=self.storage.get_flow_message(peer_id, user_id) or 0)
            return
        topup_amount = parse_topup_command(text)
        if topup_amount is not None:
            if self._panel_access(peer_id, user_id, now):
                self._do_topup(peer_id, user_id, topup_amount, message, now)
            return
        writeoff_amount = parse_writeoff_command(text)
        if writeoff_amount is not None:
            if self._panel_access(peer_id, user_id, now):
                self._do_writeoff(peer_id, user_id, writeoff_amount, message, now)
            return
        if self._handle_pending(peer_id, user_id, text, message, now):
            return
        self._maybe_bonus(peer_id, user_id, text, now)

    def _handle_pending(self, peer_id: int, user_id: int, text: str,
                        message: dict, now: int) -> bool:
        key = (peer_id, user_id)
        pending = self._pending.get(key)
        if not pending:
            return False
        if now - int(pending.get('at', 0)) > PENDING_TTL_SECONDS:
            self._pending.pop(key, None)
            return False
        kind = pending.get('kind')
        amount = parse_amount(text)
        cmid = int(pending.get('cmid') or 0)
        if kind == 'stake_amount':
            stake_kind = str(pending.get('k') or '')
            if stake_kind not in ('user', 'bot'):
                self._pending.pop(key, None)
                return True
            balance = self.storage.get_balance(peer_id, user_id)
            if amount is None:
                if (text or '').strip().isdigit():
                    self._render_flow(
                        peer_id, user_id, cmid, custom_stake_invalid(balance),
                        keyboard=keyboard_dumps(
                            custom_stake_keyboard(stake_kind, user_id)),
                        image='bet', now=now)
                    self._pending[key] = {
                        'kind': 'stake_amount', 'k': stake_kind, 'at': now, 'cmid': cmid,
                    }
                    return True
                return False
            if amount > balance:
                self._render_flow(
                    peer_id, user_id, cmid, custom_stake_error(balance),
                    keyboard=keyboard_dumps(stakes_keyboard(stake_kind, 0, user_id)),
                    image='bet', now=now)
                self._pending[key] = {
                    'kind': 'stake_amount', 'k': stake_kind, 'at': now, 'cmid': cmid,
                }
                return True
            self._pending.pop(key, None)
            self._render_flow(peer_id, user_id, cmid, side_prompt(amount),
                              keyboard=keyboard_dumps(
                                  sides_keyboard(stake_kind, amount, user_id)),
                              image='side', now=now)
            return True
        if kind == 'transfer_amount':
            if amount is None:
                return False
            self._pending.pop(key, None)
            self._do_transfer(peer_id, user_id, int(pending.get('to') or 0), amount, now,
                              cmid=cmid)
            return True
        if kind == 'transfer_reply':
            if amount is None:
                return False
            reply = message.get('reply_message') if isinstance(message, dict) else None
            target = _to_int(reply.get('from_id')) if isinstance(reply, dict) else 0
            self._pending.pop(key, None)
            if target <= 0:
                self._respond(peer_id, user_id, cmid, transfer_reply_no_target(), now)
                return True
            self._do_transfer(peer_id, user_id, target, amount, now, cmid=cmid)
            return True
        return False

    def _maybe_bonus(self, peer_id: int, user_id: int, text: str, now: int) -> bool:
        stripped = (text or '').strip()
        if not stripped or stripped[0] in '!/':
            return False
        if len(stripped) < 2:
            return False
        if not self.storage.bump_message(peer_id, user_id, stripped):
            return False
        balance = self.storage.add_balance(peer_id, user_id, 1)
        self.storage.add_earned(peer_id, user_id, day_msk(now), 1)
        name = self._display_name(user_id, now)
        self._send_temp(peer_id, bonus_text(user_mention(user_id, name), balance),
                        now=now, user_id=user_id)
        return True

    def _do_topup(self, peer_id: int, user_id: int, amount: int, message: dict,
                  now: int) -> None:
        """Админ пополняет баланс игрока командой !пополнить N (реплаем на его сообщение)."""
        reply = message.get('reply_message') if isinstance(message, dict) else None
        if not isinstance(reply, dict):
            self._send_temp(peer_id, TOPUP_NO_REPLY, now=now, user_id=user_id)
            return
        target = _to_int(reply.get('from_id'))
        if target <= 0:
            self._send_temp(peer_id, TOPUP_BAD_TARGET, now=now, user_id=user_id)
            return
        balance = self.storage.add_balance(peer_id, target, amount)
        target_name = self._display_name(target, now)
        actor_name = self._display_name(user_id, now)
        self._send_temp(peer_id, topup_done_text(
            user_mention(user_id, actor_name), user_mention(target, target_name),
            amount, balance), now=now, user_id=user_id)
        logger.info('Пополнение: админ %s → %s +%s W-Coin (беседа %s)',
                    user_id, target, amount, peer_id)

    def _do_writeoff(self, peer_id: int, user_id: int, amount: int, message: dict,
                     now: int) -> None:
        """Админ списывает W-Coin с игрока командой !списать N (реплаем на его сообщение)."""
        reply = message.get('reply_message') if isinstance(message, dict) else None
        if not isinstance(reply, dict):
            self._send_temp(peer_id, WRITEOFF_NO_REPLY, now=now, user_id=user_id)
            return
        target = _to_int(reply.get('from_id'))
        if target <= 0:
            self._send_temp(peer_id, WRITEOFF_BAD_TARGET, now=now, user_id=user_id)
            return
        target_name = self._display_name(target, now)
        mention = user_mention(target, target_name)
        if not self.storage.try_hold(peer_id, target, amount):
            balance = self.storage.get_balance(peer_id, target)
            self._send_temp(peer_id, writeoff_insufficient_text(mention, balance),
                            now=now, user_id=user_id)
            return
        balance = self.storage.get_balance(peer_id, target)
        actor_name = self._display_name(user_id, now)
        self._send_temp(peer_id, writeoff_done_text(
            user_mention(user_id, actor_name), mention, amount, balance),
            now=now, user_id=user_id)
        logger.info('Списание: админ %s ← %s −%s W-Coin (беседа %s)',
                    user_id, target, amount, peer_id)

    # --- личный кабинет ---

    def send_profile(self, peer_id: int, user_id: int) -> None:
        now = int(self.clock())
        pend = self._pending.get((peer_id, user_id))
        if pend and pend.get('kind') == 'stake_amount':
            self._pending.pop((peer_id, user_id), None)
        balance = self.storage.get_balance(peer_id, user_id)
        earned = self.storage.get_earned(peer_id, user_id, day_msk(now))
        name = self._display_name(user_id, now)
        text = profile_text(user_mention(user_id, name), balance, earned)
        kb = keyboard_dumps(profile_keyboard(user_id))
        flow_id = self.storage.get_flow_message(peer_id, user_id) or 0
        if flow_id:
            self._render_flow(peer_id, user_id, flow_id, text, keyboard=kb,
                              image='profile', now=now)
            return
        sent_id = self._send(peer_id, text, keyboard=kb, image='profile',
                             actor_id=user_id, now=now)
        if sent_id:
            self.storage.set_flow_message(peer_id, user_id, sent_id, now)
            self._schedule_delete(peer_id, sent_id, now)

    def _send_top(self, peer_id: int, kind: str, now: int, user_id: int = 0) -> None:
        """Топ W-Coin: беседа (за всё время) или общий (за всё время и за неделю)."""
        if kind == 'global':
            all_time_rows = self.storage.top_balances(10)
            week_rows = self.storage.top_earned_since(week_start_day(now), 10)
            names: dict[int, str] = {}
            for uid, _ in list(all_time_rows) + list(week_rows):
                if uid not in names:
                    names[uid] = user_mention(uid, self._display_name(uid, now))
            all_time = [(names[uid], total) for uid, total in all_time_rows]
            week = [(names[uid], total) for uid, total in week_rows]
            self._send_temp(peer_id, global_top_text(all_time, week),
                            now=now, user_id=user_id or None)
            return
        rows = self.storage.top_chat_balances(peer_id, 10)
        if not rows:
            self._send_temp(peer_id, TOP_EMPTY_CHAT, now=now, user_id=user_id or None)
            return
        lines = [TOP_CHAT_TITLE]
        for i, (uid, total) in enumerate(rows, 1):
            name = self._display_name(uid, now)
            lines.append(top_line(i, user_mention(uid, name), total))
        self._send_temp(peer_id, '\n'.join(lines), now=now, user_id=user_id or None)

    # --- колбэки ---

    def handle_message_event(self, obj: dict) -> None:
        event_id = obj.get('event_id')
        user_id = _to_int(obj.get('user_id'))
        peer_id = _to_int(obj.get('peer_id'))
        if not event_id or user_id <= 0 or peer_id <= 0:
            return
        payload = _parse_payload(obj.get('payload'))
        c = str(payload.get('c') or '')
        cmid = _to_int(obj.get('conversation_message_id'))
        logger.info('Нажатие кнопки: peer=%s user=%s c=%s cmid=%s payload=%r',
                    peer_id, user_id, c, cmid, obj.get('payload'))
        now = int(self.clock())
        self._expire_games(now)
        snack: Optional[str] = None
        try:
            if c == 'adm':
                snack = self._admin_event(peer_id, user_id, payload, now)
            elif c == 'admopen':
                owner = _to_int(payload.get('o'))
                if owner <= 0:
                    snack = BTN_OUTDATED
                elif owner != user_id:
                    snack = BTN_NOT_YOURS
                else:
                    snack = self._open_panel_from_chat(user_id, now)
            elif c == 'again':
                owner = _to_int(payload.get('o'))
                if owner <= 0 or cmid <= 0:
                    snack = BTN_OUTDATED
                elif owner != user_id:
                    snack = BTN_NOT_YOURS
                else:
                    snack = self._play_again(peer_id, user_id,
                                             str(payload.get('k') or ''), cmid, now)
            elif c == 'ca':
                # Служебные кнопки админ-панели беседы — только в личных сообщениях сообщества.
                if peer_id >= 2_000_000_000 or peer_id != user_id:
                    snack = ADMIN_NO_ACCESS
                else:
                    snack = self._chat_admin_event(peer_id, user_id, payload, now)
            elif c == 'join':
                # Публичная кнопка: её жмёт соперник, а не владелец меню.
                snack = self._join_game(peer_id, user_id, _to_int(payload.get('g')), now)
            elif c in PERSONAL_ACTIONS:
                owner = _to_int(payload.get('o'))
                if owner <= 0:
                    snack = BTN_OUTDATED
                elif owner != user_id:
                    snack = BTN_NOT_YOURS
                elif cmid <= 0:
                    snack = BTN_OUTDATED
                else:
                    snack = self._personal_action(peer_id, user_id, c, payload, cmid, now)
        finally:
            logger.info('Ответ на кнопку c=%s: snack=%r', c, snack)
            self._answer_event(event_id, user_id, peer_id, snack)

    def _personal_action(self, peer_id: int, user_id: int, c: str, payload: dict,
                         cmid: int, now: int) -> Optional[str]:
        """Личные шаги сценария: всё происходит в одном сообщении (правим его)."""
        pend = self._pending.get((peer_id, user_id))
        if pend and pend.get('kind') == 'stake_amount':
            self._pending.pop((peer_id, user_id), None)
        if c == 'play':
            kind = str(payload.get('k') or '')
            if kind not in ('user', 'bot'):
                return None
            balance = self.storage.get_balance(peer_id, user_id)
            self._render_flow(peer_id, user_id, cmid, bet_prompt(balance, kind),
                              keyboard=keyboard_dumps(stakes_keyboard(kind, 0, user_id)),
                              image='bet', now=now)
            return '💵 Выберите ставку'
        if c == 'stakes':
            kind = str(payload.get('k') or '')
            page = 1 if _to_int(payload.get('p')) == 1 else 0
            if kind not in ('user', 'bot'):
                return None
            balance = self.storage.get_balance(peer_id, user_id)
            self._render_flow(peer_id, user_id, cmid, bet_prompt(balance, kind),
                              keyboard=keyboard_dumps(stakes_keyboard(kind, page, user_id)),
                              image='bet', now=now)
            return '💵 Выберите ставку'
        if c == 'custom':
            kind = str(payload.get('k') or '')
            if kind not in ('user', 'bot'):
                return None
            balance = self.storage.get_balance(peer_id, user_id)
            self._render_flow(peer_id, user_id, cmid, custom_stake_prompt(balance),
                              keyboard=keyboard_dumps(custom_stake_keyboard(kind, user_id)),
                              image='bet', now=now)
            self._pending[(peer_id, user_id)] = {
                'kind': 'stake_amount', 'k': kind, 'at': now, 'cmid': cmid,
            }
            return '✏️ Введи сумму ставки'
        if c == 'stake':
            kind = str(payload.get('k') or '')
            stake = _to_int(payload.get('a'))
            if kind not in ('user', 'bot') or stake not in STAKES:
                return None
            if self.storage.get_balance(peer_id, user_id) < stake:
                return INSUFFICIENT
            self._render_flow(peer_id, user_id, cmid, side_prompt(stake),
                              keyboard=keyboard_dumps(sides_keyboard(kind, stake, user_id)),
                              image='side', now=now)
            return '🎯 Выберите сторону'
        if c == 'side':
            kind = str(payload.get('k') or '')
            stake = _to_int(payload.get('a'))
            side = str(payload.get('s') or '')
            if kind not in ('user', 'bot') or stake <= 0 or side not in SIDES:
                return None
            if kind == 'bot':
                return self._play_bot(peer_id, user_id, cmid, stake, side, now)
            return self._create_user_game(peer_id, user_id, cmid, stake, side, now)
        if c == 'transfer':
            self._render_flow(peer_id, user_id, cmid, TRANSFER_CHOOSE_METHOD,
                              keyboard=keyboard_dumps(transfer_methods_keyboard(user_id)),
                              image='transfer', now=now)
            return '💸 Выберите способ'
        if c == 'trm':
            return self._transfer_method(peer_id, user_id, cmid,
                                         str(payload.get('m') or ''), now)
        if c == 'trto':
            return self._transfer_to(peer_id, user_id, cmid, _to_int(payload.get('u')), now)
        return None

    def _answer_event(self, event_id: Any, user_id: int, peer_id: int,
                      snack: Optional[str]) -> None:
        try:
            event_data = {'type': 'show_snackbar', 'text': snack} if snack else None
            self.vk.send_message_event_answer(
                event_id=str(event_id), user_id=user_id, peer_id=peer_id,
                event_data=event_data,
            )
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('Не удалось ответить на нажатие кнопки: %s', exc)

    # --- игра с ботом ---

    def _play_bot(self, peer_id: int, user_id: int, cmid: int, stake: int, side: str,
                  now: int) -> str:
        if not self.storage.try_hold(peer_id, user_id, stake):
            return INSUFFICIENT
        heads_chance, _edge = self.storage.get_chat_settings(peer_id)
        result = flip_coin(self.rng, allow_edge=False, heads_chance=heads_chance)
        win = (result == side)
        if win:
            self.storage.add_balance(peer_id, user_id, stake * 2)
            self.storage.add_earned(peer_id, user_id, day_msk(now), stake)
            final_text = bot_win_text(result, stake)
        else:
            final_text = bot_lose_text(result, stake)
        image = 'heads' if result == KIND_HEADS else 'tails'
        self._animate_coin(peer_id, user_id, cmid, final_text, image, now)
        return (f'🏆 Ты выиграл +{stake} W-Coin' if win
                else f'💔 Ты проиграл −{stake} W-Coin')

    def _animate_coin(self, peer_id: int, user_id: int, cmid: int, final_text: str,
                      final_image: Optional[str], now: int) -> None:
        mid = self._render_flow(peer_id, user_id, cmid, COIN_SPIN_TEXT_1,
                                keyboard=None, image='spin1', now=now)
        if not mid:
            return
        self.sleep(COIN_SPIN_DELAY_SECONDS)
        self._edit(peer_id, mid, COIN_SPIN_TEXT_2, keyboard='', image='spin2',
                   actor_id=user_id, now=now)
        self.sleep(COIN_SPIN_DELAY_SECONDS)
        self._edit(peer_id, mid, final_text,
                   keyboard=keyboard_dumps(again_keyboard('bot', user_id)),
                   image=final_image, actor_id=user_id, now=now)

    def _play_again(self, peer_id: int, user_id: int, kind: str, cmid: int,
                    now: int) -> Optional[str]:
        """«Сыграть ещё раз»: удаляем сообщение с результатом и шлём новое со ставками."""
        if kind not in ('bot', 'user'):
            return None
        self.storage.cancel_delete(peer_id, cmid)
        self.storage.clear_flow_by_message(peer_id, cmid)
        try:
            self.vk.delete_message(peer_id, cmid)
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('Не удалось удалить сообщение %s при «Сыграть ещё раз»: %s',
                           cmid, exc)
        balance = self.storage.get_balance(peer_id, user_id)
        kb = keyboard_dumps(stakes_keyboard(kind, 0, user_id))
        sent = self._render_flow(peer_id, user_id, 0, bet_prompt(balance, kind), keyboard=kb,
                                 image='bet', now=now)
        return '🎲 Выберите ставку' if sent else None

    # --- игра с пользователем ---

    def _create_user_game(self, peer_id: int, user_id: int, cmid: int, stake: int,
                          side: str, now: int) -> Optional[str]:
        if self.storage.has_open_game(peer_id, user_id):
            return ALREADY_OPEN_GAME
        if self.storage.get_balance(peer_id, user_id) < stake:
            return INSUFFICIENT
        game_id = self.storage.create_game(peer_id, user_id, side, stake, now)
        if game_id is None:
            return INSUFFICIENT
        name = self._display_name(user_id, now)
        text = game_created_text(user_mention(user_id, name), stake, side)
        kb = keyboard_dumps(join_keyboard(game_id))
        msg_id = self._render_flow(peer_id, user_id, cmid, text, keyboard=kb,
                                   image='bet', now=now)
        if not msg_id:
            self.storage.cancel_game(game_id, now, refund=True)
            return GAME_UNAVAILABLE
        self.storage.set_game_message(game_id, msg_id)
        self.storage.clear_flow_message(peer_id, user_id)
        # Сообщение игры тоже удаляется через минуту без активности (см. process_deletions):
        # если никто не нажал «Присоединиться», игра отменяется, ставка возвращается.
        return '🎲 Игра создана — ждём соперника!'

    def _join_game(self, peer_id: int, user_id: int, game_id: int, now: int) -> str:
        game = self.storage.get_game(game_id)
        if (not game or game['status'] != 'open'
                or _to_int(game['peer_id']) != peer_id):
            return GAME_UNAVAILABLE
        if _to_int(game['creator_id']) == user_id:
            return SELF_JOIN
        if now - _to_int(game['created_at']) > GAME_TTL_SECONDS:
            if self.storage.cancel_game(game_id, now, refund=True):
                if game.get('message_id'):
                    self._edit(peer_id, int(game['message_id']),
                               game_cancelled_text(int(game['stake'])), keyboard='',
                               actor_id=_to_int(game['creator_id']), now=now)
            return GAME_EXPIRED
        stake = int(game['stake'])
        if not self.storage.try_hold(peer_id, user_id, stake):
            return INSUFFICIENT
        heads_chance, edge_enabled = self.storage.get_chat_settings(peer_id)
        result = flip_coin(self.rng, allow_edge=bool(edge_enabled), heads_chance=heads_chance)
        creator_id = _to_int(game['creator_id'])
        if result == 'edge':
            winner_id: Optional[int] = None
            final_text = game_result_text('edge', None, stake)
            image: Optional[str] = 'edge'
            snack = '😳 Монетка встала на ребро! Ставки сгорели.'
        else:
            winner_id = creator_id if result == game['side'] else user_id
            winner_name = self._display_name(winner_id, now)
            final_text = game_result_text(result, user_mention(winner_id, winner_name), stake)
            image = 'heads' if result == KIND_HEADS else 'tails'
            self.storage.add_balance(peer_id, winner_id, stake * 2)
            self.storage.add_earned(peer_id, winner_id, day_msk(now), stake)
            won = (winner_id == user_id)
            snack = (f'🏆 Ты выиграл +{stake} W-Coin!' if won
                     else f'💔 Ты проиграл −{stake} W-Coin')
        self.storage.finish_game(game_id, result, winner_id, now)
        again = keyboard_dumps(again_keyboard('user', creator_id))
        if game.get('message_id'):
            self._edit(peer_id, int(game['message_id']), final_text,
                       keyboard=again, image=image, actor_id=creator_id, now=now)
        else:
            self._send_temp(peer_id, final_text, image=image, now=now,
                            user_id=creator_id or None, keyboard=again)
        return snack

    def _expire_games(self, now: int) -> None:
        try:
            expired = self.storage.expire_games(now, GAME_TTL_SECONDS)
        except Exception:  # noqa: BLE001 — не должен ронять обработку
            logger.exception('Не удалось отменить просроченные игры')
            return
        for gid in expired:
            game = self.storage.get_game(gid)
            if not game:
                continue
            if game.get('message_id'):
                self._edit(int(game['peer_id']), int(game['message_id']),
                           game_cancelled_text(int(game['stake'])), keyboard='',
                           actor_id=int(game['creator_id']), now=now)

    # --- переводы ---

    def _do_transfer(self, peer_id: int, from_user: int, to_user: int, amount: int,
                     now: int, cmid: int = 0) -> bool:
        def reply(text: str) -> None:
            self._respond(peer_id, from_user, cmid, text, now)

        if to_user <= 0:
            return False
        if to_user == from_user:
            reply(TRANSFER_SELF)
            return False
        if amount <= 0:
            reply(TRANSFER_BAD_AMOUNT)
            return False
        if not self.storage.transfer(peer_id, from_user, to_user, amount):
            reply(INSUFFICIENT)
            return False
        from_name = self._display_name(from_user, now)
        to_name = self._display_name(to_user, now)
        reply(transfer_ok_text(user_mention(from_user, from_name),
                               user_mention(to_user, to_name), amount))
        return True

    def _transfer_method(self, peer_id: int, user_id: int, cmid: int, method: str,
                         now: int) -> str:
        key = (peer_id, user_id)
        if method == 'reply':
            self._pending[key] = {'kind': 'transfer_reply', 'at': now, 'cmid': cmid}
            self._render_flow(peer_id, user_id, cmid, TRANSFER_REPLY_PROMPT,
                              keyboard=None, image='transfer', now=now)
        elif method == 'mention':
            self._render_flow(peer_id, user_id, cmid, TRANSFER_MENTION_PROMPT,
                              keyboard=None, image='transfer', now=now)
        elif method == 'members':
            members = self._chat_members(peer_id, user_id, now)
            if members is None:
                self._render_flow(peer_id, user_id, cmid, TRANSFER_MEMBERS_UNAVAILABLE,
                                  keyboard=None, image='transfer', now=now)
            elif not members:
                self._render_flow(peer_id, user_id, cmid, TRANSFER_NO_MEMBERS,
                                  keyboard=None, image='transfer', now=now)
            else:
                self._render_flow(peer_id, user_id, cmid, TRANSFER_MEMBERS_PROMPT,
                                  keyboard=keyboard_dumps(members_keyboard(members, user_id)),
                                  image='transfer', now=now)
        return '✅ Готово'

    def _chat_members(self, peer_id: int, user_id: int, now: int) -> Optional[list[tuple[int, str]]]:
        try:
            ids, profiles = self.vk.get_conversation_members(peer_id)
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('getConversationMembers не сработал: %s', exc)
            return None
        ids = [uid for uid in ids if uid != user_id]
        if not ids:
            return []
        missing = [uid for uid in ids if not profiles.get(uid)]
        if missing:
            try:
                fetched = self.vk.get_first_names(missing)
                profiles.update({k: v for k, v in fetched.items() if v})
            except (VkApiError, requests.RequestException):
                pass
        result: list[tuple[int, str]] = []
        for uid in ids[:9]:
            name = profiles.get(uid) or self._display_name(uid, now)
            result.append((uid, name))
        return result

    def _transfer_to(self, peer_id: int, user_id: int, cmid: int, target: int,
                     now: int) -> str:
        if target <= 0:
            return '🤔 Не понял получателя.'
        if target == user_id:
            return TRANSFER_SELF
        self._pending[(peer_id, user_id)] = {'kind': 'transfer_amount', 'to': target,
                                             'at': now, 'cmid': cmid}
        name = self._display_name(target, now)
        self._render_flow(peer_id, user_id, cmid,
                          transfer_amount_prompt(user_mention(target, name)),
                          keyboard=None, image='transfer', now=now)
        return '✍️ Напиши сумму числом в чат'

    # --- админ-панель в ЛС: одно редактируемое сообщение ---

    def _panel_show(self, dm_peer: int, user_id: int, text: str,
                    keyboard: Optional[str] = None, fresh: bool = False) -> Optional[int]:
        """Экран панели в ЛС: правит одно и то же сообщение, а не шлёт новые."""
        user_id = int(user_id)
        mid = None if fresh else self.storage.get_panel_message(user_id)
        if mid:
            kb = keyboard if keyboard is not None else ''
            try:
                self.vk.edit_message(peer_id=int(dm_peer), message_id=int(mid),
                                     message=text, keyboard=kb)
                self.storage.set_panel_message(user_id, int(mid), int(self.clock()))
                return int(mid)
            except (VkApiError, requests.RequestException) as exc:
                logger.warning('Не удалось обновить сообщение панели %s: %s', mid, exc)
                self.storage.clear_panel_message(user_id)
        sent = self._send(int(dm_peer), text, keyboard=keyboard)
        if sent:
            self.storage.set_panel_message(user_id, int(sent), int(self.clock()))
        return sent

    # --- общая админ-панель (ADMIN_IDS) ---

    def _send_admin_menu(self, peer_id: int, user_id: Optional[int] = None,
                         fresh: bool = False) -> Optional[int]:
        return self._panel_show(peer_id, user_id if user_id is not None else peer_id,
                                ADMIN_MENU_TEXT,
                                keyboard=keyboard_dumps(admin_menu_keyboard()), fresh=fresh)

    def _admin_event(self, peer_id: int, user_id: int, payload: dict, now: int) -> Optional[str]:
        if user_id not in self.config.admin_ids:
            return ADMIN_NO_ACCESS
        action = str(payload.get('a') or '')
        old_pending = self._pending.get((peer_id, user_id))
        if old_pending and str(old_pending.get('kind') or '').startswith('adm_'):
            self._pending.pop((peer_id, user_id), None)
        back = keyboard_dumps(admin_back_keyboard())
        if action == 'menu':
            self._send_admin_menu(peer_id, user_id)
        elif action == 'stats':
            self._send_admin_stats(peer_id, now, user_id)
        elif action == 'user':
            self._pending[(peer_id, user_id)] = {'kind': 'adm_user', 'at': now}
            self._panel_show(peer_id, user_id, ADMIN_USER_PROMPT, keyboard=back)
        elif action in ('add', 'sub'):
            self._admin_choose_chat(peer_id, user_id, _to_int(payload.get('u')), action, now)
        elif action == 'peer':
            target = _to_int(payload.get('u'))
            chat_peer = _to_int(payload.get('p'))
            mode = str(payload.get('m') or '')
            if target <= 0 or chat_peer <= 0 or mode not in ('add', 'sub'):
                return None
            self._pending[(peer_id, user_id)] = {
                'kind': 'adm_amount', 'u': target, 'peer': chat_peer, 'mode': mode, 'at': now,
            }
            name = self._display_name(target, now)
            self._panel_show(peer_id, user_id,
                             admin_amount_prompt(user_mention(target, name), chat_peer, mode),
                             keyboard=back)
        elif action == 'games':
            self._send_admin_games(peer_id, now, user_id)
        elif action == 'cancel':
            return self._admin_cancel_game(peer_id, user_id, _to_int(payload.get('g')), now)
        return None

    def _send_admin_stats(self, peer_id: int, now: int, user_id: Optional[int] = None) -> None:
        stats = self.storage.count_stats(day_msk(now))
        lines = [
            '📊 Статистика W-Coin',
            f'Пользователей: {stats["users"]}',
            f'Бесед: {stats["chats"]}',
            f'Суммарный баланс: {stats["total_balance"]} W-Coin',
            f'Заработано сегодня: {stats["earned_today"]} W-Coin',
            f'Игр всего: {stats["games_total"]} (открытых {stats["games_open"]}, '
            f'завершённых {stats["games_finished"]}, отменённых {stats["games_cancelled"]})',
        ]
        top = self.storage.top_balances(5)
        if top:
            lines.append('Топ по балансу:')
            for i, (uid, total) in enumerate(top, 1):
                name = self._display_name(uid, now)
                lines.append(f'{i}. {user_mention(uid, name)} — {total} W-Coin')
        self._panel_show(peer_id, user_id if user_id is not None else peer_id,
                         '\n'.join(lines), keyboard=keyboard_dumps(admin_back_keyboard()))

    def _admin_choose_chat(self, peer_id: int, admin_id: int, target: int,
                           mode: str, now: int) -> None:
        if target <= 0:
            return
        self._pending.pop((peer_id, admin_id), None)
        wallets = self.storage.list_user_wallets(target)
        if wallets:
            self._panel_show(peer_id, admin_id, admin_chats_prompt(),
                             keyboard=keyboard_dumps(admin_chats_keyboard(target, mode, wallets)))
        else:
            self._pending[(peer_id, admin_id)] = {
                'kind': 'adm_peer', 'u': target, 'mode': mode, 'at': now,
            }
            self._panel_show(peer_id, admin_id, ADMIN_PEER_PROMPT,
                             keyboard=keyboard_dumps(admin_back_keyboard()))

    def _send_admin_games(self, peer_id: int, now: int, user_id: Optional[int] = None) -> None:
        uid = user_id if user_id is not None else peer_id
        games = self.storage.list_open_games(8)
        if not games:
            self._panel_show(peer_id, uid, ADMIN_GAMES_EMPTY,
                             keyboard=keyboard_dumps(admin_back_keyboard()))
            return
        lines = ['🎮 Открытые игры:']
        for game in games:
            creator_id = int(game['creator_id'])
            name = self._display_name(creator_id, now)
            left = max(0, GAME_TTL_SECONDS - (now - int(game['created_at'])))
            side_title = SIDE_TITLES.get(str(game['side']), str(game['side']))
            lines.append(
                f'#{game["id"]} · {user_mention(creator_id, name)} · '
                f'{game["stake"]} W-Coin на «{side_title}» · беседа {game["peer_id"]} · '
                f'осталось {max(1, left // 60)} мин'
            )
        self._panel_show(peer_id, uid, '\n'.join(lines),
                         keyboard=keyboard_dumps(admin_games_keyboard(games)))

    def _admin_cancel_game(self, peer_id: int, user_id: int, game_id: int,
                           now: int) -> Optional[str]:
        game = self.storage.get_game(game_id) if game_id > 0 else None
        if not game or game['status'] != 'open':
            return ADMIN_GAME_UNAVAILABLE
        if not self.storage.cancel_game(game_id, now, refund=True):
            return ADMIN_GAME_UNAVAILABLE
        if game.get('message_id'):
            self._edit(int(game['peer_id']), int(game['message_id']),
                       game_cancelled_text(int(game['stake'])), keyboard='',
                       actor_id=int(game['creator_id']), now=now)
        self._panel_show(peer_id, user_id,
                         admin_game_cancelled_text(game_id, int(game['stake'])),
                         keyboard=keyboard_dumps(admin_back_keyboard()))
        return 'Игра отменена'

    def _send_admin_user(self, peer_id: int, target: int, now: int,
                         user_id: Optional[int] = None) -> None:
        name = self._display_name(target, now)
        wallets = self.storage.list_user_wallets(target)
        self._panel_show(peer_id, user_id if user_id is not None else peer_id,
                         admin_user_card_text(user_mention(target, name), wallets),
                         keyboard=keyboard_dumps(admin_user_keyboard(target)))

    def _resolve_user_target(self, text: str, now: int) -> Optional[int]:
        """ID пользователя из ввода админа: ID, ссылка, упоминание, @ник или ник ВК."""
        target = parse_user_ref(text)
        if target is not None and target > 0:
            return target
        screen_name = extract_screen_name(text)
        if not screen_name:
            return None
        try:
            uid = self.vk.resolve_screen_name(screen_name)
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('Не удалось resolveScreenName(%s): %s', screen_name, exc)
            return None
        return int(uid) if uid and int(uid) > 0 else None

    def _handle_admin_pending(self, peer_id: int, admin_id: int, text: str, now: int) -> bool:
        key = (peer_id, admin_id)
        pending = self._pending.get(key)
        if not pending:
            return False
        if now - int(pending.get('at', 0)) > PENDING_TTL_SECONDS:
            self._pending.pop(key, None)
            return False
        kind = pending.get('kind')
        back = keyboard_dumps(admin_back_keyboard())
        if kind == 'adm_user':
            target = self._resolve_user_target(text, now)
            if target is None:
                self._panel_show(peer_id, admin_id, ADMIN_USER_BAD, keyboard=back)
                return True
            self._pending.pop(key, None)
            self._send_admin_user(peer_id, target, now, admin_id)
            return True
        if kind == 'adm_peer':
            chat_peer = parse_amount(text)
            if chat_peer is None:
                self._panel_show(peer_id, admin_id, ADMIN_PEER_BAD, keyboard=back)
                return True
            target = _to_int(pending.get('u'))
            mode = str(pending.get('mode') or '')
            if target <= 0 or mode not in ('add', 'sub'):
                self._pending.pop(key, None)
                return True
            self._pending[key] = {
                'kind': 'adm_amount', 'u': target, 'peer': chat_peer, 'mode': mode, 'at': now,
            }
            name = self._display_name(target, now)
            self._panel_show(peer_id, admin_id,
                             admin_amount_prompt(user_mention(target, name), chat_peer, mode),
                             keyboard=back)
            return True
        if kind == 'adm_amount':
            target = _to_int(pending.get('u'))
            chat_peer = _to_int(pending.get('peer'))
            mode = str(pending.get('mode') or '')
            if target <= 0 or chat_peer <= 0 or mode not in ('add', 'sub'):
                self._pending.pop(key, None)
                return True
            name = self._display_name(target, now)
            prompt = admin_amount_prompt(user_mention(target, name), chat_peer, mode)
            amount = parse_amount(text)
            if amount is None:
                self._panel_show(peer_id, admin_id, ADMIN_AMOUNT_BAD + '\n\n' + prompt,
                                 keyboard=back)
                return True
            if mode == 'add':
                balance = self.storage.add_balance(chat_peer, target, amount)
                delta = amount
            else:
                if not self.storage.try_hold(chat_peer, target, amount):
                    self._panel_show(peer_id, admin_id,
                                     ADMIN_SUB_INSUFFICIENT + '\n\n' + prompt, keyboard=back)
                    return True
                balance = self.storage.get_balance(chat_peer, target)
                delta = -amount
            self._pending.pop(key, None)
            self._panel_show(peer_id, admin_id,
                             admin_done_text(user_mention(target, name), chat_peer, delta, balance),
                             keyboard=back)
            return True
        return False

    # --- админ-панель беседы (владелец и назначенные им админы) ---

    def _chat_roles(self, peer_id: int, now: int, refresh: bool = False) -> dict[int, str]:
        """Роли участников беседы ({user_id: 'owner'|'admin'|'member'}) с кэшем."""
        peer_id = int(peer_id)
        cached = self._roles_cache.get(peer_id)
        if not refresh and cached is not None and now - cached[0] < PANEL_ROLES_TTL_SECONDS:
            return cached[1]
        try:
            roles = self.vk.get_conversation_roles(peer_id)
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('Не удалось получить роли участников peer_id=%s: %s', peer_id, exc)
            return cached[1] if cached is not None else {}
        if not isinstance(roles, dict):
            roles = {}
        self._roles_cache[peer_id] = (int(now), roles)
        return roles

    def _panel_access(self, peer_id: int, user_id: int, now: int,
                      refresh: bool = False) -> bool:
        """Есть ли у user_id доступ к админ-панели беседы.

        Доступ есть у владельца беседы, у назначенных им админов (пока они админы в ВК)
        и у супер-админов бота из ADMIN_IDS.
        """
        if int(peer_id) < 2_000_000_000 or int(user_id) <= 0:
            return False
        if int(user_id) in self.config.admin_ids:
            known = {int(p) for p in self.storage.list_chats()}
            if int(peer_id) in known:
                return True
        roles = self._chat_roles(peer_id, now, refresh=refresh)
        role = roles.get(int(user_id))
        if role == 'owner':
            return True
        if role == 'admin' and self.storage.is_chat_admin(peer_id, user_id):
            return True
        return False

    def _manageable_chats(self, user_id: int, now: int) -> list[tuple[int, str]]:
        """Беседы, где бот есть, а user_id — владелец, назначенный админ или супер-админ."""
        out: list[tuple[int, str]] = []
        is_super = int(user_id) in self.config.admin_ids
        for peer_id in self.storage.list_chats():
            if int(peer_id) < 2_000_000_000:
                continue
            roles = self._chat_roles(peer_id, now, refresh=True)
            role = roles.get(int(user_id))
            if role == 'owner':
                out.append((int(peer_id), 'owner'))
            elif role == 'admin' and (is_super or self.storage.is_chat_admin(peer_id, user_id)):
                out.append((int(peer_id), 'admin'))
            elif is_super:
                out.append((int(peer_id), 'admin'))
        return out

    def _decorate_keyboard(self, keyboard, peer_id: int, actor_id: Optional[int],
                           now: Optional[int]):
        """Добавляет кнопку «Админ панель» под ответом бота адресату с доступом."""
        if actor_id is None or int(peer_id) < 2_000_000_000 or int(actor_id) <= 0:
            return keyboard
        now_i = int(self.clock()) if now is None else int(now)
        if not self._panel_access(peer_id, actor_id, now_i):
            return keyboard
        base = None
        if isinstance(keyboard, dict):
            base = keyboard
        elif isinstance(keyboard, str) and keyboard.strip():
            try:
                parsed = json.loads(keyboard)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                base = parsed
        buttons = [list(row) for row in (base or {}).get('buttons', [])] if base else []
        if sum(len(row) for row in buttons) >= MAX_INLINE_BUTTONS:
            # Клавиатура уже полная (10 кнопок — лимит ВК): кнопку панели не добавляем,
            # иначе ВК отклонит сообщение с ошибкой 911.
            return keyboard
        buttons.append([admin_panel_button(actor_id)])
        return keyboard_dumps({'inline': True, 'buttons': buttons})

    def _send_chat_list(self, dm_peer: int, user_id: int, chats: list[tuple[int, str]],
                        now: int, page: int = 0, fresh: bool = False) -> Optional[int]:
        """Главный экран панели — выбор беседы (показывается всегда, даже если она одна)."""
        pages = max(1, (len(chats) + CA_CHAT_LIST_PAGE_SIZE - 1) // CA_CHAT_LIST_PAGE_SIZE)
        page = max(0, min(int(page), pages - 1))
        start = page * CA_CHAT_LIST_PAGE_SIZE
        chunk = chats[start:start + CA_CHAT_LIST_PAGE_SIZE]
        kb = keyboard_dumps(ca_chat_list_keyboard(
            chunk, page=page, pages=pages, is_super_admin=user_id in self.config.admin_ids))
        return self._panel_show(dm_peer, user_id, CA_CHAT_LIST, keyboard=kb, fresh=fresh)

    def _open_panel_from_chat(self, user_id: int, now: int) -> Optional[str]:
        """Нажата кнопка «Админ панель» в беседе: присылаем панель в ЛС сообщества."""
        chats = self._manageable_chats(user_id, now)
        if not chats:
            return ADMIN_NO_ACCESS
        sent = self._send_chat_list(user_id, user_id, chats, now, fresh=True)
        if not sent:
            return CA_DM_HINT_SNACK
        return CA_OPENED_SNACK

    def _open_admin_entry(self, dm_peer: int, user_id: int, now: int) -> None:
        """Команда «админ» в ЛС сообщества: панель бесед или общая админ-панель."""
        chats = self._manageable_chats(user_id, now)
        if chats:
            self._send_chat_list(dm_peer, user_id, chats, now, fresh=True)
            return
        if user_id in self.config.admin_ids:
            self._send_admin_menu(dm_peer, user_id, fresh=True)
            return
        self._send(dm_peer, WELCOME_HINT,
                   keyboard=keyboard_dumps(invite_keyboard(self.config.group_id)))

    def _send_chat_menu(self, dm_peer: int, user_id: int, chat_peer: int,
                        now: int) -> Optional[int]:
        chats = self._manageable_chats(user_id, now)
        role = None
        for peer_id, r in chats:
            if peer_id == int(chat_peer):
                role = r
                break
        if role is None:
            return self._panel_show(dm_peer, user_id, CA_NO_ACCESS)
        heads, edge = self.storage.get_chat_settings(chat_peer)
        kb = keyboard_dumps(ca_menu_keyboard(
            chat_peer, is_owner=(role == 'owner'),
            is_super=(user_id in self.config.admin_ids)))
        return self._panel_show(dm_peer, user_id, ca_menu_text(chat_peer, heads, edge),
                                keyboard=kb)

    def _send_chat_admins(self, dm_peer: int, user_id: int, chat_peer: int,
                          page: int, now: int) -> Optional[int]:
        roles = self._chat_roles(chat_peer, now, refresh=True)
        back_kb = keyboard_dumps(ca_back_keyboard('open', chat_peer))
        if roles.get(int(user_id)) != 'owner':
            return self._panel_show(dm_peer, user_id, CA_OWNER_ONLY, keyboard=back_kb)
        admins = sorted(uid for uid, role in roles.items() if role == 'admin')
        if not admins:
            return self._panel_show(dm_peer, user_id, CA_ADMINS_EMPTY, keyboard=back_kb)
        pages = max(1, (len(admins) + CA_ADMINS_PAGE_SIZE - 1) // CA_ADMINS_PAGE_SIZE)
        page = max(0, min(int(page), pages - 1))
        start = page * CA_ADMINS_PAGE_SIZE
        chunk = admins[start:start + CA_ADMINS_PAGE_SIZE]
        granted = set(self.storage.get_chat_admins(chat_peer))
        items = [(uid, self._display_name(uid, now), uid in granted) for uid in chunk]
        kb = keyboard_dumps(ca_admins_keyboard(chat_peer, items, page=page, pages=pages))
        return self._panel_show(dm_peer, user_id, ca_admins_text(chat_peer), keyboard=kb)

    def _notify_other_admins(self, chat_peer: int, actor_id: int, text: str,
                             exclude: Optional[set] = None) -> None:
        """Уведомляет в ЛС назначенных админов беседы, кроме автора изменения."""
        recipients = set(self.storage.get_chat_admins(chat_peer))
        recipients.discard(int(actor_id))
        if exclude:
            recipients -= {int(x) for x in exclude}
        for uid in sorted(recipients):
            self._send(uid, text)

    def _toggle_chat_admin(self, dm_peer: int, user_id: int, chat_peer: int,
                           target: int, page: int, now: int) -> Optional[str]:
        roles = self._chat_roles(chat_peer, now, refresh=True)
        if roles.get(int(user_id)) != 'owner':
            return ADMIN_NO_ACCESS
        if target <= 0 or roles.get(int(target)) != 'admin':
            self._send_chat_admins(dm_peer, user_id, chat_peer, page, now)
            return CA_TARGET_NOT_ADMIN
        name = self._display_name(target, now)
        mention = user_mention(target, name)
        if self.storage.is_chat_admin(chat_peer, target):
            self.storage.remove_chat_admin(chat_peer, target)
            self._notify_other_admins(chat_peer, user_id, ca_revoke_done(chat_peer, mention))
        else:
            self.storage.add_chat_admin(chat_peer, target, user_id, now)
            actor_name = self._display_name(user_id, now)
            self._send(target, ca_delegate_notice(
                user_mention(user_id, actor_name), chat_peer))
            self._notify_other_admins(chat_peer, user_id, ca_grant_done(chat_peer, mention),
                                      exclude={target})
        self._send_chat_admins(dm_peer, user_id, chat_peer, page, now)
        return '✅ Готово'

    def _chat_admin_event(self, dm_peer: int, user_id: int, payload: dict,
                          now: int) -> Optional[str]:
        action = str(payload.get('a') or '')
        chat_peer = _to_int(payload.get('p'))
        old_pending = self._pending.get((dm_peer, user_id))
        if old_pending and str(old_pending.get('kind') or '').startswith('ca_'):
            self._pending.pop((dm_peer, user_id), None)
        if action in ('home', 'chats'):
            chats = self._manageable_chats(user_id, now)
            if not chats:
                self._panel_show(dm_peer, user_id, CA_NO_ACCESS)
                return None
            self._send_chat_list(dm_peer, user_id, chats, now, page=_to_int(payload.get('pg')))
            return None
        if action == 'open':
            self._send_chat_menu(dm_peer, user_id, chat_peer, now)
            return None
        if not self._panel_access(chat_peer, user_id, now, refresh=True):
            self._panel_show(dm_peer, user_id, CA_NO_ACCESS)
            return ADMIN_NO_ACCESS
        if action == 'bal':
            self._panel_show(dm_peer, user_id, ca_balance_menu(chat_peer),
                             keyboard=keyboard_dumps(ca_balance_keyboard(chat_peer)))
        elif action == 'chance':
            heads, _edge = self.storage.get_chat_settings(chat_peer)
            self._pending[(dm_peer, user_id)] = {
                'kind': 'ca_chance', 'peer': chat_peer, 'at': now,
            }
            self._panel_show(dm_peer, user_id, ca_chance_prompt(heads),
                             keyboard=keyboard_dumps(ca_back_keyboard('open', chat_peer)))
            return '🎲 Пришли число от 0 до 100'
        elif action == 'edge':
            _heads, edge = self.storage.get_chat_settings(chat_peer)
            new_edge = not edge
            self.storage.set_edge_enabled(chat_peer, new_edge, user_id, now)
            actor_name = self._display_name(user_id, now)
            self._notify_other_admins(
                chat_peer, user_id,
                ca_edge_notice(user_mention(user_id, actor_name), chat_peer, new_edge))
            self._send_chat_menu(dm_peer, user_id, chat_peer, now)
            return f'🪙 Ребро: {"включено" if new_edge else "отключено"}'
        elif action in ('baladd', 'balsub'):
            mode = 'add' if action == 'baladd' else 'sub'
            self._pending[(dm_peer, user_id)] = {
                'kind': 'ca_bal_user', 'peer': chat_peer, 'mode': mode, 'at': now,
            }
            self._panel_show(dm_peer, user_id, CA_USER_PROMPT,
                             keyboard=keyboard_dumps(ca_back_keyboard('bal', chat_peer)))
            return '🔎 Жду ID пользователя'
        elif action == 'admins':
            self._send_chat_admins(dm_peer, user_id, chat_peer,
                                   _to_int(payload.get('pg')), now)
        elif action == 'toggleadm':
            return self._toggle_chat_admin(dm_peer, user_id, chat_peer,
                                           _to_int(payload.get('u')),
                                           _to_int(payload.get('pg')), now)
        return None

    def _parse_percent(self, text: str) -> Optional[int]:
        s = (text or '').strip()
        if not s.isdigit() or len(s) > 3:
            return None
        value = int(s)
        return value if 0 <= value <= 100 else None

    def _handle_chat_panel_pending(self, dm_peer: int, user_id: int, text: str,
                                   now: int) -> bool:
        key = (dm_peer, user_id)
        pending = self._pending.get(key)
        if not pending or not str(pending.get('kind') or '').startswith('ca_'):
            return False
        if now - int(pending.get('at', 0)) > PENDING_TTL_SECONDS:
            self._pending.pop(key, None)
            return False
        kind = pending.get('kind')
        chat_peer = _to_int(pending.get('peer'))
        if not self._panel_access(chat_peer, user_id, now, refresh=True):
            self._pending.pop(key, None)
            self._panel_show(dm_peer, user_id, CA_NO_ACCESS)
            return True
        back_open = keyboard_dumps(ca_back_keyboard('open', chat_peer))
        back_bal = keyboard_dumps(ca_back_keyboard('bal', chat_peer))
        if kind == 'ca_chance':
            heads, _edge = self.storage.get_chat_settings(chat_peer)
            value = self._parse_percent(text)
            if value is None:
                self._panel_show(dm_peer, user_id,
                                 CA_CHANCE_BAD + '\n\n' + ca_chance_prompt(heads),
                                 keyboard=back_open)
                return True
            self._pending.pop(key, None)
            self.storage.set_heads_chance(chat_peer, value, user_id, now)
            actor_name = self._display_name(user_id, now)
            self._notify_other_admins(
                chat_peer, user_id,
                ca_chance_notice(user_mention(user_id, actor_name), chat_peer, value))
            self._send_chat_menu(dm_peer, user_id, chat_peer, now)
            return True
        if kind == 'ca_bal_user':
            target = self._resolve_user_target(text, now)
            if target is None or target <= 0:
                self._panel_show(dm_peer, user_id,
                                 CA_USER_BAD + '\n\n' + CA_USER_PROMPT, keyboard=back_bal)
                return True
            mode = str(pending.get('mode') or '')
            if mode not in ('add', 'sub'):
                self._pending.pop(key, None)
                return True
            pending['kind'] = 'ca_bal_amount'
            pending['u'] = int(target)
            pending['at'] = now
            name = self._display_name(target, now)
            self._panel_show(dm_peer, user_id,
                             ca_amount_prompt(user_mention(target, name), chat_peer, mode),
                             keyboard=back_bal)
            return True
        if kind == 'ca_bal_amount':
            target = _to_int(pending.get('u'))
            mode = str(pending.get('mode') or '')
            if target <= 0 or mode not in ('add', 'sub'):
                self._pending.pop(key, None)
                return True
            name = self._display_name(target, now)
            mention = user_mention(target, name)
            prompt = ca_amount_prompt(mention, chat_peer, mode)
            amount = parse_amount(text)
            if amount is None:
                self._panel_show(dm_peer, user_id, CA_AMOUNT_BAD + '\n\n' + prompt,
                                 keyboard=back_bal)
                return True
            if mode == 'add':
                balance = self.storage.add_balance(chat_peer, target, amount)
                delta = amount
            else:
                if not self.storage.try_hold(chat_peer, target, amount):
                    self._panel_show(dm_peer, user_id,
                                     CA_SUB_INSUFFICIENT + '\n\n' + prompt, keyboard=back_bal)
                    return True
                balance = self.storage.get_balance(chat_peer, target)
                delta = -amount
            self._pending.pop(key, None)
            actor_name = self._display_name(user_id, now)
            self._notify_other_admins(
                chat_peer, user_id,
                ca_balance_notice(user_mention(user_id, actor_name), mention,
                                  chat_peer, delta, balance))
            self._panel_show(dm_peer, user_id,
                             ca_balance_done(mention, chat_peer, delta, balance),
                             keyboard=keyboard_dumps(ca_balance_keyboard(chat_peer)))
            return True
        return False

    # --- имена ---

    def _display_name(self, user_id: int, now: int) -> str:
        cached_name, updated_at = self.storage.get_user(user_id)
        if cached_name and updated_at is not None and now - updated_at < NAME_CACHE_TTL_SECONDS:
            return cached_name
        name = ''
        try:
            name = self.vk.get_user_first_name(user_id)
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('users.get не сработал для id=%s: %s', user_id, exc)
        if name:
            try:
                self.storage.save_user_name(user_id, name, now)
            except Exception:  # noqa: BLE001 — кэш имени не должен ронять игру
                logger.exception('Не удалось сохранить имя пользователя id=%s', user_id)
            return name
        return cached_name or FALLBACK_NAME

    # --- отправка ---

    def _send(self, peer_id: int, text: str, keyboard: Optional[str] = None,
              image: Optional[str] = None, actor_id: Optional[int] = None,
              now: Optional[int] = None) -> Optional[int]:
        attachment = self.photos.get(image) if image else None
        kb = self._decorate_keyboard(keyboard, peer_id, actor_id, now)
        try:
            response = self.vk.send_message(
                peer_id=peer_id, message=text, keyboard=kb, attachment=attachment
            )
        except (VkApiError, requests.RequestException) as exc:
            logger.error('Не удалось отправить сообщение в peer_id=%s: %s', peer_id, exc)
            return None
        mid = _extract_message_id(response)
        if not mid:
            logger.warning('messages.send не вернул id сообщения (peer_id=%s): %r',
                           peer_id, response)
        return mid

    def _schedule_delete(self, peer_id: int, message_id: int, now: int) -> None:
        """Ставит сообщение бота в беседе в очередь автоудаления."""
        if self.config.autodelete_seconds <= 0 or not message_id:
            return
        if int(peer_id) < 2_000_000_000:
            return
        self.storage.schedule_delete(
            peer_id, int(message_id), int(now) + int(self.config.autodelete_seconds)
        )

    def _send_temp(self, peer_id: int, text: str, keyboard: Optional[str] = None,
                   image: Optional[str] = None, now: Optional[int] = None,
                   user_id: Optional[int] = None) -> Optional[int]:
        """Отправляет сообщение и планирует его автоудаление (в беседе)."""
        mid = self._send(peer_id, text, keyboard=keyboard, image=image,
                         actor_id=user_id, now=now)
        if mid:
            self._schedule_delete(peer_id, mid, int(self.clock()) if now is None else int(now))
        return mid

    def process_deletions(self, now: Optional[int] = None) -> int:
        """Удаляет сообщения бота, срок которых истёк."""
        now_i = int(self.clock()) if now is None else int(now)
        due = self.storage.take_due_deletions(now_i)
        for peer_id, message_id in due:
            # Если сообщение было открытой игрой, на которую никто не нажал, —
            # отменяем игру и возвращаем ставку создателю.
            for gid in self.storage.cancel_games_by_message(peer_id, message_id, now_i):
                logger.info('Игра #%s отменена: сообщение удалено по автоудалению', gid)
            try:
                self.vk.delete_message(peer_id, message_id)
            except (VkApiError, requests.RequestException) as exc:
                logger.warning('Не удалось удалить сообщение %s в peer_id=%s: %s',
                               message_id, peer_id, exc)
            self.storage.clear_flow_by_message(peer_id, message_id)
        return len(due)

    def _edit(self, peer_id: int, message_id: int, text: str,
              keyboard: Optional[str] = None, image: Optional[str] = None,
              actor_id: Optional[int] = None, now: Optional[int] = None) -> bool:
        attachment = self.photos.get(image) if image else None
        kb = self._decorate_keyboard('' if keyboard is None else keyboard,
                                     peer_id, actor_id, now)
        if kb is None:
            kb = ''
        try:
            self.vk.edit_message(
                peer_id=peer_id, message_id=message_id, message=text,
                keyboard=kb, attachment=attachment,
            )
            self._schedule_delete(peer_id, message_id, int(self.clock()))
            return True
        except (VkApiError, requests.RequestException) as exc:
            logger.warning('Не удалось изменить сообщение %s в peer_id=%s: %s',
                           message_id, peer_id, exc)
            return False

    def _render_flow(self, peer_id: int, user_id: int, message_id: int, text: str,
                     keyboard: Optional[str] = None, image: Optional[str] = None,
                     now: Optional[int] = None) -> Optional[int]:
        """Показывает шаг сценария в одном сообщении: правит его либо шлёт новое."""
        now_i = int(self.clock()) if now is None else int(now)
        if message_id:
            kb_edit = '' if keyboard is None else keyboard
            if self._edit(peer_id, message_id, text, keyboard=kb_edit, image=image,
                          actor_id=user_id, now=now_i):
                self.storage.set_flow_message(peer_id, user_id, message_id, now_i)
                return message_id
        sent_id = self._send(peer_id, text, keyboard=keyboard, image=image,
                             actor_id=user_id, now=now_i)
        if sent_id:
            self.storage.set_flow_message(peer_id, user_id, sent_id, now_i)
            self._schedule_delete(peer_id, sent_id, now_i)
        return sent_id

    def _respond(self, peer_id: int, user_id: int, cmid: int, text: str, now: int) -> None:
        """Ответ пользователю: в его сообщении-сценарии или разовым сообщением."""
        if cmid:
            self._render_flow(peer_id, user_id, cmid, text, keyboard=None, now=now)
        else:
            self._send_temp(peer_id, text, now=now, user_id=user_id)

    # --- цикл Bots Long Poll ---

    def run_polling(self, stop_event: Optional[threading.Event] = None,
                    wait: Optional[int] = None) -> None:
        wait = int(wait if wait is not None else self.config.poll_wait)
        group_id = self.config.group_id
        server: Optional[str] = None
        key: Optional[str] = None
        ts: Optional[str] = None
        delay = 1.0

        while not (stop_event is not None and stop_event.is_set()):
            if self.config.autodelete_seconds > 0:
                try:
                    self.process_deletions()
                except Exception:  # noqa: BLE001 — удаление не должно ломать опрос
                    logger.exception('Ошибка при удалении устаревших сообщений')
            if server is None or key is None or ts is None:
                try:
                    server, key, ts = self.vk.get_long_poll_server(group_id)
                except VkApiError as exc:
                    if exc.code in FATAL_API_CODES:
                        raise FatalBotError(
                            f'Ошибка авторизации VK ({exc.code}: {exc.message}) — проверьте VK_TOKEN и права.'
                        ) from exc
                    logger.warning('Не удалось получить Long Poll сервер: %s', exc)
                    self._wait(stop_event, delay)
                    delay = min(delay * 2, 30.0)
                    continue
                except requests.RequestException as exc:
                    logger.warning('Сетевая ошибка при получении Long Poll сервера: %s', exc)
                    self._wait(stop_event, delay)
                    delay = min(delay * 2, 30.0)
                    continue
                delay = 1.0
                logger.info('Long Poll: сессия получена (ts=%s)', ts)

            try:
                data = self.vk.poll_long_poll(server, key, ts, wait=wait)
            except requests.RequestException as exc:
                logger.warning('Long Poll: сетевая ошибка: %s', exc)
                self._wait(stop_event, 1.0)
                continue
            except ValueError as exc:
                logger.warning('Long Poll: некорректный ответ: %s', exc)
                self._wait(stop_event, 1.0)
                continue

            failed = data.get('failed')
            if failed:
                logger.warning('Long Poll вернул failed=%s', failed)
                if failed == 1:
                    ts = str(data.get('ts', ts))
                else:
                    server = key = ts = None
                continue

            new_ts = data.get('ts')
            if new_ts is not None:
                ts = str(new_ts)
            for update in data.get('updates') or []:
                try:
                    self.handle_update(update)
                except Exception:  # noqa: BLE001 — одно событие не должно ломать опрос
                    logger.exception('Ошибка при обработке события')
            if self.config.autodelete_seconds > 0:
                try:
                    self.process_deletions()
                except Exception:  # noqa: BLE001 — удаление не должно ломать опрос
                    logger.exception('Ошибка при удалении устаревших сообщений')

    def _wait(self, stop_event: Optional[threading.Event], seconds: float) -> None:
        if stop_event is not None and hasattr(stop_event, 'wait'):
            stop_event.wait(seconds)
        else:
            time.sleep(seconds)


def setup_logging(level_name: str) -> None:
    level = getattr(logging, str(level_name).upper(), logging.INFO)
    logging.basicConfig(level=level, format='%(asctime)s %(levelname)s %(name)s: %(message)s')


def main(env: Optional[Mapping[str, str]] = None) -> int:
    try:
        config = load_config(env)
    except ConfigError as exc:
        print(f'Ошибка конфигурации: {exc}', file=sys.stderr)
        return 1
    setup_logging(config.log_level)
    vk = VkClient(config.token, api_version=config.api_version)
    try:
        storage = Storage(config.db_path)
    except Exception as exc:  # noqa: BLE001
        logger.error('Не удалось открыть базу данных %s: %s', config.db_path, exc)
        return 1
    bot = WCoinBot(vk, storage, config, photos=load_photos())

    logger.info('Запуск бота «W-Coin»: сообщество %s, API v%s', config.group_id, config.api_version)
    logger.info('База данных: %s', config.db_path)

    stop_event = threading.Event()

    def _handle_signal(signum, _frame) -> None:
        logger.info('Получен сигнал %s — завершаю работу', signum)
        stop_event.set()

    for sig_name in ('SIGINT', 'SIGTERM'):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_signal)
            except (ValueError, OSError):
                pass

    try:
        bot.run_polling(stop_event=stop_event)
    except FatalBotError as exc:
        logger.error('%s', exc)
        return 1
    except KeyboardInterrupt:
        logger.info('Остановлено пользователем')
    finally:
        storage.close()
    logger.info('Бот остановлен')
    return 0


if __name__ == '__main__':
    sys.exit(main())
