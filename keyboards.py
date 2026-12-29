# -*- coding: utf-8 -*-
"""Inline-клавиатуры бота «W-Coin».

Цвета кнопок (поле color в объекте кнопки, поддерживается ВК для callback-кнопок):
primary — синий, positive — зелёный, negative — красный, secondary — светлый/серый.
"""

from __future__ import annotations

import json
from typing import Optional

from game import SIDES, STAKES_PAGE_1, STAKES_PAGE_2
from texts import INVITE_BUTTON_LABEL

# Общее мини-приложение ВК «Добавить в чат». Открывается по ссылке
# https://vk.com/app<APP_ID>_-<group_id> и показывает список бесед пользователя,
# в которые можно пригласить сообщество (как в «Чилиметре»). В сообществе должно быть
# включено «Разрешать добавлять сообщество в чаты».
ADD_TO_CHAT_APP_ID = 6441755

PRIMARY = 'primary'
POSITIVE = 'positive'
NEGATIVE = 'negative'
SECONDARY = 'secondary'

# Порядок цветов для чередования кнопок (синий, зелёный, красный, розовый/светлый).
BUTTON_COLORS = (PRIMARY, POSITIVE, NEGATIVE, SECONDARY)

SIDE_BUTTON_LABELS = {'heads': '🦅 Орёл', 'tails': '🪙 Решка'}
CUSTOM_STAKE_LABEL = '✏️ Своя ставка'


def add_to_chat_link(group_id: int) -> str:
    """Ссылка для кнопки «Добавить бота в беседу»: мини-приложение ВК выбора беседы."""
    return f'https://vk.com/app{ADD_TO_CHAT_APP_ID}_-{int(group_id)}'


def invite_keyboard(group_id: int) -> dict:
    """Inline-кнопка «Добавить бота в беседу» на всю ширину сообщения (open_link)."""
    return _kb([[
        {
            'action': {
                'type': 'open_link',
                'link': add_to_chat_link(group_id),
                'label': INVITE_BUTTON_LABEL,
            },
        }
    ]])


def _cb(label: str, payload: dict, color: str = SECONDARY) -> dict:
    button: dict = {
        'action': {
            'type': 'callback',
            'label': label[:40],
            'payload': json.dumps(payload, ensure_ascii=False, separators=(',', ':')),
        }
    }
    if color:
        button['color'] = color
    return button


def _kb(rows: list[list[dict]]) -> dict:
    return {'inline': True, 'buttons': rows}


def _owner(owner_id: Optional[int]) -> dict:
    """Поле владельца кнопки в payload: реагировать должен только он."""
    return {'o': int(owner_id)} if owner_id is not None else {}


def profile_keyboard(user_id: Optional[int] = None) -> dict:
    """Кабинет: три кнопки из ТЗ."""
    own = _owner(user_id)
    return _kb([
        [_cb('🎮 Сыграть с пользователем', {'c': 'play', 'k': 'user', **own}, PRIMARY)],
        [_cb('🤖 Сыграть с ботом', {'c': 'play', 'k': 'bot', **own}, POSITIVE)],
        [_cb('💸 Отправить баланс пользователю', {'c': 'transfer', **own}, SECONDARY)],
    ])


def stakes_keyboard(kind: str, page: int = 0, owner_id: Optional[int] = None) -> dict:
    """Ставки: 13 номиналов на 2 страницах (8 + 5), «Своя ставка» и навигация."""
    own = _owner(owner_id)
    items = STAKES_PAGE_2 if page == 1 else STAKES_PAGE_1
    buttons = [
        _cb(str(v), {'c': 'stake', 'k': kind, 'a': v, **own},
            BUTTON_COLORS[i % len(BUTTON_COLORS)])
        for i, v in enumerate(items)
    ]
    rows = [buttons[i:i + 4] for i in range(0, len(buttons), 4)]
    rows.append([_cb(CUSTOM_STAKE_LABEL, {'c': 'custom', 'k': kind, **own}, POSITIVE)])
    if page == 0:
        rows.append([_cb('➡️ Ещё ставки', {'c': 'stakes', 'k': kind, 'p': 1, **own},
                         PRIMARY)])
    else:
        rows.append([_cb('⬅️ Назад', {'c': 'stakes', 'k': kind, 'p': 0, **own}, SECONDARY)])
    return _kb(rows)


def custom_stake_keyboard(kind: str, owner_id: Optional[int] = None) -> dict:
    """Ввод своей ставки: только кнопка возврата к выбору пресетов."""
    own = _owner(owner_id)
    return _kb([[_cb('⬅️ Назад', {'c': 'stakes', 'k': kind, 'p': 0, **own}, SECONDARY)]])


def sides_keyboard(kind: str, stake: int, owner_id: Optional[int] = None) -> dict:
    own = _owner(owner_id)
    return _kb([[
        _cb(SIDE_BUTTON_LABELS[SIDES[0]],
            {'c': 'side', 'k': kind, 'a': stake, 's': SIDES[0], **own}, POSITIVE),
        _cb(SIDE_BUTTON_LABELS[SIDES[1]],
            {'c': 'side', 'k': kind, 'a': stake, 's': SIDES[1], **own}, NEGATIVE),
    ]])


def join_keyboard(game_id: int) -> dict:
    """Кнопка «Присоединиться» — публичная: её жмёт соперник, а не владелец."""
    return _kb([[_cb('🤝 Присоединиться', {'c': 'join', 'g': int(game_id)}, POSITIVE)]])


def again_keyboard(kind: str, owner_id: int) -> dict:
    """Кнопка «Сыграть ещё раз» под результатом игры (владелец — участник игры)."""
    return _kb([[
        _cb('🔄 Сыграть ещё раз', {'c': 'again', 'k': kind, 'o': int(owner_id)}, POSITIVE),
    ]])


def transfer_methods_keyboard(owner_id: Optional[int] = None) -> dict:
    own = _owner(owner_id)
    return _kb([
        [_cb('↩️ Ответить на сообщение', {'c': 'trm', 'm': 'reply', **own}, PRIMARY)],
        [_cb('📝 Упомянуть', {'c': 'trm', 'm': 'mention', **own}, POSITIVE)],
        [_cb('👥 Выбрать из участников', {'c': 'trm', 'm': 'members', **own}, SECONDARY)],
    ])


def members_keyboard(members: list[tuple[int, str]], owner_id: Optional[int] = None) -> dict:
    """Кнопки участников: до 9 человек (лимит inline-клавиатуры — 10 кнопок)."""
    own = _owner(owner_id)
    buttons = [
        _cb(name, {'c': 'trto', 'u': int(uid), **own},
            BUTTON_COLORS[i % len(BUTTON_COLORS)])
        for i, (uid, name) in enumerate(members[:9])
    ]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    return _kb(rows)


# --- админ-панель ---

def admin_menu_keyboard() -> dict:
    return _kb([
        [_cb('📊 Статистика', {'c': 'adm', 'a': 'stats'}, PRIMARY)],
        [_cb('👤 Пользователь', {'c': 'adm', 'a': 'user'}, POSITIVE)],
        [_cb('🎮 Открытые игры', {'c': 'adm', 'a': 'games'}, SECONDARY)],
    ])


def admin_back_keyboard() -> dict:
    """Кнопка «Назад» для общей админ-панели в ЛС (возврат в её меню)."""
    return _kb([[_cb('⬅️ Назад', {'c': 'adm', 'a': 'menu'}, SECONDARY)]])


def admin_user_keyboard(user_id: int) -> dict:
    uid = int(user_id)
    return _kb([
        [_cb('➕ Выдать', {'c': 'adm', 'a': 'add', 'u': uid}, POSITIVE),
         _cb('➖ Списать', {'c': 'adm', 'a': 'sub', 'u': uid}, NEGATIVE)],
        [_cb('⬅️ Назад', {'c': 'adm', 'a': 'menu'}, SECONDARY)],
    ])


def admin_chats_keyboard(user_id: int, mode: str, wallets: list[tuple[int, int]]) -> dict:
    rows = [
        [_cb(f'Беседа {peer_id} · {balance} W-Coin',
             {'c': 'adm', 'a': 'peer', 'u': int(user_id), 'p': int(peer_id), 'm': mode},
             PRIMARY)]
        for peer_id, balance in wallets[:8]
    ]
    rows.append([_cb('⬅️ Назад', {'c': 'adm', 'a': 'menu'}, SECONDARY)])
    return _kb(rows)


def admin_games_keyboard(games: list[dict]) -> dict:
    rows = [
        [_cb(f'❌ Отменить #{int(game["id"])}',
             {'c': 'adm', 'a': 'cancel', 'g': int(game['id'])}, NEGATIVE)]
        for game in games[:8]
    ]
    rows.append([_cb('⬅️ Назад', {'c': 'adm', 'a': 'menu'}, SECONDARY)])
    return _kb(rows)


# --- админ-панель беседы (кнопка в чате и меню в ЛС) ---

def admin_panel_button(owner_id: int) -> dict:
    """Кнопка «Админ панель» под ответами бота в беседе (только для владельца кнопки)."""
    return _cb('⚙️ Админ панель', {'c': 'admopen', 'o': int(owner_id)}, PRIMARY)


def ca_chat_list_keyboard(chats: list[tuple[int, str]], page: int = 0, pages: int = 1,
                          is_super_admin: bool = False) -> dict:
    """Главный экран панели: выбор беседы (без кнопки «Назад»)."""
    rows = [
        [_cb(f'🏠 Беседа {int(peer_id)}', {'c': 'ca', 'a': 'open', 'p': int(peer_id)},
             PRIMARY)]
        for peer_id, _role in chats
    ]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(_cb('◀️ Пред.', {'c': 'ca', 'a': 'home', 'pg': int(page) - 1},
                           SECONDARY))
        if page + 1 < pages:
            nav.append(_cb('След. ▶️', {'c': 'ca', 'a': 'home', 'pg': int(page) + 1},
                           SECONDARY))
        rows.append(nav)
    if is_super_admin:
        rows.append([_cb('🛠 Общая админ-панель', {'c': 'adm', 'a': 'menu'}, POSITIVE)])
    return _kb(rows)


def ca_menu_keyboard(peer_id: int, is_owner: bool = False, is_super: bool = False) -> dict:
    p = int(peer_id)
    rows = [
        [_cb('💰 Баланс', {'c': 'ca', 'a': 'bal', 'p': p}, POSITIVE),
         _cb('🎲 Шанс орла', {'c': 'ca', 'a': 'chance', 'p': p}, PRIMARY)],
        [_cb('🪙 Ребро', {'c': 'ca', 'a': 'edge', 'p': p}, PRIMARY)],
    ]
    if is_owner:
        rows.append([_cb('👑 Открыть админ-панель админу',
                         {'c': 'ca', 'a': 'admins', 'p': p}, POSITIVE)])
    if is_super:
        rows.append([_cb('🛠 Общая админ-панель', {'c': 'adm', 'a': 'menu'}, PRIMARY)])
    rows.append([_cb('⬅️ Назад', {'c': 'ca', 'a': 'home'}, SECONDARY)])
    return _kb(rows)


def ca_balance_keyboard(peer_id: int) -> dict:
    p = int(peer_id)
    return _kb([
        [_cb('➕ Выдать', {'c': 'ca', 'a': 'baladd', 'p': p}, POSITIVE),
         _cb('➖ Списать', {'c': 'ca', 'a': 'balsub', 'p': p}, NEGATIVE)],
        [_cb('⬅️ Назад', {'c': 'ca', 'a': 'open', 'p': p}, SECONDARY)],
    ])


def ca_back_keyboard(action: str, peer_id: int = 0) -> dict:
    """Клавиатура с одной кнопкой «Назад» (возврат к меню action)."""
    payload: dict = {'c': 'ca', 'a': action}
    if int(peer_id) > 0:
        payload['p'] = int(peer_id)
    return _kb([[_cb('⬅️ Назад', payload, SECONDARY)]])


def ca_admins_keyboard(peer_id: int, admins: list[tuple[int, str, bool]],
                       page: int = 0, pages: int = 1) -> dict:
    p = int(peer_id)
    buttons = [
        _cb(('✅ ' if granted else '⬜ ') + str(name)[:36],
            {'c': 'ca', 'a': 'toggleadm', 'p': p, 'u': int(uid), 'pg': int(page)},
            POSITIVE if granted else SECONDARY)
        for uid, name, granted in admins
    ]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(_cb('◀️ Пред.', {'c': 'ca', 'a': 'admins', 'p': p,
                                        'pg': int(page) - 1}, SECONDARY))
        if page + 1 < pages:
            nav.append(_cb('След. ▶️', {'c': 'ca', 'a': 'admins', 'p': p,
                                        'pg': int(page) + 1}, SECONDARY))
        rows.append(nav)
    rows.append([_cb('⬅️ Назад', {'c': 'ca', 'a': 'open', 'p': p}, SECONDARY)])
    return _kb(rows)


def dumps(keyboard: dict) -> str:
    """Сериализует клавиатуру в JSON-строку для параметра keyboard."""
    return json.dumps(keyboard, ensure_ascii=False)
