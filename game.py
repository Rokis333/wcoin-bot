# -*- coding: utf-8 -*-
"""Чистая логика W-Coin: команды, ставки, исходы монетки, переводы."""

from __future__ import annotations

import re
import time

KIND_HEADS = 'heads'
KIND_TAILS = 'tails'
SIDES = (KIND_HEADS, KIND_TAILS)
SIDE_TITLES = {KIND_HEADS: 'Орёл', KIND_TAILS: 'Решка'}

STAKES = (1, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 50000)
STAKES_PAGE_1 = STAKES[:8]   # 1..500
STAKES_PAGE_2 = STAKES[8:]   # 1000..50000

EDGE_CHANCE = 0.01        # 1% «ребро» в игре с человеком
DEFAULT_HEADS_CHANCE = 50  # шанс орла по умолчанию, % (решка — остальное)
GAME_TTL_SECONDS = 600    # сколько ждём соперника
MSG_BONUS_EVERY = 10      # бонус за 10 сообщений
PENDING_TTL_SECONDS = 300 # сколько ждём ввод суммы перевода
AUTODELETE_SECONDS = 60   # через сколько секунд бот удаляет своё сообщение в беседе
COIN_SPIN_DELAY_SECONDS = 1.5  # пауза между кадрами псевдоанимации вращения монетки, сек
WEEK_DAYS = 7             # окно недельного топа (календарные дни по МСК, включая сегодня)

PROFILE_COMMAND_RE = re.compile(r'^\s*[!/]?\s*(?:коин|коины|монетка)\s*$', re.IGNORECASE)
TRANSFER_COMMAND_RE = re.compile(r'^\s*[!/]\s*перевод\b(.*)$', re.IGNORECASE | re.DOTALL)
ADMIN_COMMAND_RE = re.compile(r'^\s*[!/]?\s*(?:админ|admin)\s*$', re.IGNORECASE)
ADMIN_BALANCE_RE = re.compile(r'^\s*[!/]\s*баланс\b(.*)$', re.IGNORECASE | re.DOTALL)
TOP_COMMAND_RE = re.compile(r'^\s*[!/]\s*топ\s+коин(?:\s+(общий|все|всё))?\s*$', re.IGNORECASE)
# Общий топ как в Чили-боте: !общий коин (можно без слэша, а также «общий топ [коин]»).
GLOBAL_TOP_COMMAND_RE = re.compile(
    r'^\s*[!/]?\s*общий\s+(?:топ(?:\s+(?:коин|коины))?|(?:коин|коины))\s*$',
    re.IGNORECASE,
)
TOPUP_COMMAND_RE = re.compile(r'^\s*[!/]\s*пополнить\s+(\d+)\s*$', re.IGNORECASE)
WRITEOFF_COMMAND_RE = re.compile(r'^\s*[!/]\s*списать\s+(\d+)\s*$', re.IGNORECASE)

_MENTION_RE = re.compile(r'\[id(\d+)\|[^\]]*\]')
_LINK_RE = re.compile(r'(?:https?://)?(?:m\.)?vk\.(?:com|ru)/id(\d+)', re.IGNORECASE)
_ID_RE = re.compile(r'(?<!\w)id(\d+)(?!\w)', re.IGNORECASE)
_DIGITS_RE = re.compile(r'(?<!\d)(\d+)(?!\d)')
_AMOUNT_RE = re.compile(r'^\s*(\d+)\s*$')
_VK_URL_RE = re.compile(
    r'^\s*(?:https?://)?(?:m\.)?(?:vk\.(?:com|ru)|vk\.me)/([A-Za-z0-9_.]+)/?(?:[?#].*)?\s*$',
    re.IGNORECASE,
)
_SCREEN_NAME_RE = re.compile(r'^\s*@?([A-Za-z][A-Za-z0-9_.]{2,})\s*$')


def is_profile_command(text: str | None) -> bool:
    """True, если текст — коин/коины/монетка (без слэша, с / или !)."""
    return bool(text and PROFILE_COMMAND_RE.match(text))


def _extract_user_ref(text: str) -> int | None:
    """ID пользователя из упоминания [idN|Имя], ссылки vk.com/idN или idN."""
    if not text:
        return None
    mm = _MENTION_RE.search(text)
    if mm:
        return int(mm.group(1))
    mm = _LINK_RE.search(text)
    if mm:
        return int(mm.group(1))
    mm = _ID_RE.search(text)
    if mm:
        return int(mm.group(1))
    return None


def parse_user_ref(text: str | None) -> int | None:
    """ID пользователя из упоминания, ссылки vk.com/idN, idN или просто числа."""
    if not text:
        return None
    ref = _extract_user_ref(text)
    if ref:
        return ref
    stripped = str(text).strip()
    if stripped.isdigit():
        value = int(stripped)
        return value if value > 0 else None
    return None


def extract_screen_name(text: str | None) -> str | None:
    """Короткое имя ВК из @ник, ссылки vk.com/ник или просто ника (не из числовых ссылок)."""
    if not text:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    m = _VK_URL_RE.match(raw)
    if m:
        segment = m.group(1)
        if segment.isdigit():
            return None
        if segment.lower().startswith('id') and segment[2:].isdigit():
            return None  # числовую ссылку разбирает parse_user_ref
        return segment
    m2 = _SCREEN_NAME_RE.match(raw)
    if m2:
        return m2.group(1)
    return None


def parse_transfer_command(text: str | None) -> tuple[int, int] | None:
    """(user_id, amount) из команды «/перевод <цель> <сумма>» или None.

    Цель — упоминание [id123|Имя], ссылка vk.com/id123 или id123.
    """
    if not text:
        return None
    m = TRANSFER_COMMAND_RE.match(text)
    if not m:
        return None
    rest = m.group(1).strip()
    if not rest:
        return None
    target = _extract_user_ref(rest)
    if not target:
        return None
    cleaned = _MENTION_RE.sub(' ', rest)
    cleaned = _LINK_RE.sub(' ', cleaned)
    cleaned = _ID_RE.sub(' ', cleaned)
    dm = _DIGITS_RE.search(cleaned)
    if not dm:
        return None
    return target, int(dm.group(1))


def is_admin_command(text: str | None) -> bool:
    """True, если текст — «админ», «/админ», «!админ» или «admin»."""
    return bool(text and ADMIN_COMMAND_RE.match(text))


def parse_balance_command(text: str | None) -> int | None:
    """ID пользователя из команды «/баланс <цель>» (для админов) или None."""
    if not text:
        return None
    m = ADMIN_BALANCE_RE.match(text)
    if not m:
        return None
    rest = m.group(1).strip()
    if not rest:
        return None
    ref = _extract_user_ref(rest)
    if ref:
        return ref
    if rest.isdigit():
        value = int(rest)
        return value if value > 0 else None
    return None


def parse_top_command(text: str | None) -> str | None:
    """'chat' для /топ коин, 'global' для /топ коин общий (или /топ коин все), иначе None."""
    if not text:
        return None
    m = TOP_COMMAND_RE.match(text)
    if not m:
        return None
    return 'global' if m.group(1) else 'chat'


def parse_global_top_command(text: str | None) -> bool:
    """True для общего топа «!общий коин» / «/общий коин» / «общий коин»."""
    return bool(text and GLOBAL_TOP_COMMAND_RE.match(text))


def parse_amount(text: str | None) -> int | None:
    """Целое положительное число из сообщения или None."""
    if not text:
        return None
    m = _AMOUNT_RE.match(text)
    if not m:
        return None
    value = int(m.group(1))
    return value if value > 0 else None


def parse_topup_command(text: str | None) -> int | None:
    """Сумма из команды «!пополнить 50» (или /пополнить 50); иначе None."""
    if not text:
        return None
    m = TOPUP_COMMAND_RE.match(text)
    if not m:
        return None
    value = int(m.group(1))
    return value if value > 0 else None


def parse_writeoff_command(text: str | None) -> int | None:
    """Сумма из команды «!списать 50» (или /списать 50); иначе None."""
    if not text:
        return None
    m = WRITEOFF_COMMAND_RE.match(text)
    if not m:
        return None
    value = int(m.group(1))
    return value if value > 0 else None


def flip_coin(rng, allow_edge: bool = True,
              heads_chance: int | float = DEFAULT_HEADS_CHANCE) -> str:
    """Исход броска: 'heads', 'tails' или 'edge' (только если allow_edge).

    heads_chance — шанс орла в процентах (0..100); решка выпадает с вероятностью
    100 − heads_chance. При 100 орёл выпадает всегда, при 0 — всегда решка.
    """
    if allow_edge and rng.random() < EDGE_CHANCE:
        return 'edge'
    threshold = max(0.0, min(100.0, float(heads_chance))) / 100.0
    return KIND_HEADS if rng.random() < threshold else KIND_TAILS


def other_side(side: str) -> str:
    """Противоположная сторона монетки."""
    return KIND_TAILS if side == KIND_HEADS else KIND_HEADS


def day_msk(now: int | float) -> str:
    """Дата YYYY-MM-DD по Москве (UTC+3) для момента now."""
    return time.strftime('%Y-%m-%d', time.gmtime(int(now) + 3 * 3600))


def week_start_day(now: int | float, days: int = WEEK_DAYS) -> str:
    """Первый день недельного окна (7 календарных дней по МСК, включая сегодня)."""
    return day_msk(int(now) - (int(days) - 1) * 86400)
