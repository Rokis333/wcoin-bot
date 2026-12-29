# -*- coding: utf-8 -*-
"""Тексты сообщений бота «W-Coin»."""

from __future__ import annotations

FALLBACK_NAME = 'Игрок'


def user_mention(user_id: int, name: str) -> str:
    """Кликабельное упоминание пользователя ВК: [id123|Иван] — ведёт на его страницу."""
    safe_name = str(name).replace('[', '').replace(']', '').replace('|', ' ').strip()
    if not safe_name:
        safe_name = FALLBACK_NAME
    return f'[id{int(user_id)}|{safe_name}]'


# Ответ в личном диалоге сообщества.
DIALOG_HINT = (
    '👋 Привет! Это W-Coin — бот-монетка для бесед 🪙. Добавь его в беседу и выдай '
    'права администратора, чтобы играть: коин, коины или монетка (можно со слэшем).'
)

WELCOME_HINT = (
    '🪙 Команды бота работают в беседах:\n'
    '👤 коин, коины или монетка (можно со слэшем) — личный кабинет\n'
    '🏆 /топ коин — топ W-Coin в беседе за всё время\n'
    '🌍 /общий коин — общий топ по всем беседам (за всё время и за неделю)\n'
    '💸 /перевод @упоминание 50 — перевести W-Coin'
)

# Ответ в личном диалоге, если команда топа написана не в беседе (как в Чили-боте).
TOP_CHAT_ONLY_TEXT = (
    'Команда /топ коин работает в беседах. Добавь бота в беседу и выдай '
    'ему права администратора — тогда он покажет топ.'
)

GLOBAL_TOP_CHAT_ONLY_TEXT = (
    'Команда !общий коин работает в беседах. Добавь бота в беседу и выдай '
    'ему права администратора — тогда он покажет общий топ.'
)

# Топы W-Coin.
TOP_CHAT_TITLE = '🏆 Топ W-Coin за всё время в этой беседе:'
TOP_EMPTY_CHAT = '🪙 В этой беседе пока ни у кого нет W-Coin — начни с /коин!'

# Общий топ по всем беседам — как в Чили-боте: два блока (за всё время и за неделю).
GLOBAL_TOP_ALL_TIME_TITLE = '📈 Общий топ W-Coin за всё время:'
GLOBAL_TOP_WEEK_TITLE = '📈 Общий топ W-Coin за неделю:'
GLOBAL_TOP_EMPTY_ALL_TIME = (
    'Пока пусто — никто ещё не заработал W-Coin. Напиши коин и стань первым!'
)
GLOBAL_TOP_EMPTY_WEEK = 'За последние 7 дней никто не заработал W-Coin. Напиши коин!'

TOP_MEDALS = ('🏆', '🥈', '🥉')


def top_line(position: int, mention: str, balance: int) -> str:
    medal = f'{TOP_MEDALS[position - 1]} ' if 1 <= position <= len(TOP_MEDALS) else ''
    return f'{medal}{position}. {mention} — {balance} W-Coin'


def global_top_text(all_time: list[tuple[str, int]],
                    week: list[tuple[str, int]]) -> str:
    """Общий топ: [(упоминание, сумма)] за всё время и за неделю."""
    lines = [GLOBAL_TOP_ALL_TIME_TITLE]
    if all_time:
        lines.extend(top_line(i, mention, total)
                     for i, (mention, total) in enumerate(all_time, start=1))
    else:
        lines.append(GLOBAL_TOP_EMPTY_ALL_TIME)
    lines.append('')
    lines.append(GLOBAL_TOP_WEEK_TITLE)
    if week:
        lines.extend(top_line(i, mention, total)
                     for i, (mention, total) in enumerate(week, start=1))
    else:
        lines.append(GLOBAL_TOP_EMPTY_WEEK)
    return '\n'.join(lines)

# Подпись inline-кнопки под ответами в личном диалоге сообщества.
# Кнопка — open_link на общее мини-приложение ВК «Добавить в чат» (app6441755),
# которое открывает список бесед пользователя (как в «Чилиметре», «Пивометре» и др.).
INVITE_BUTTON_LABEL = 'Добавить бота в беседу'

# Снекбары для чужих/устаревших кнопок (лимит снекбара ВК — 90 символов).
BTN_NOT_YOURS = '🙅 Это меню другого игрока — нажми /коин, чтобы открыть своё.'
BTN_OUTDATED = '🔄 Кнопка устарела — отправь /коин заново.'


def profile_text(mention: str, balance: int, earned_today: int) -> str:
    return (
        f'👋 Привет, {mention}!\n'
        f'💰 Твой баланс: {balance} W-Coin\n'
        f'📈 Заработано сегодня: {earned_today} W-Coin\n'
        '🎮 Можешь сыграть с любым пользователем, либо с ботом'
    )


def bet_prompt(balance: int, kind: str = 'bot') -> str:
    """Окно выбора ставки: баланс игрока и приглашение выбрать ставку."""
    title = '🤖 Игра с ботом' if kind == 'bot' else '🎮 Игра с другим игроком'
    return (
        f'{title}\n'
        f'💰 Твой баланс: {balance} W-Coin\n'
        '💵 Укажите вашу ставку:'
    )


def custom_stake_prompt(balance: int) -> str:
    return (
        '✏️ Своя ставка\n'
        f'💰 Твой баланс: {balance} W-Coin\n'
        'Напиши сумму ставки числом в эту беседу (например, 777).'
    )


def custom_stake_error(balance: int) -> str:
    return (
        f'❌ Недостаточно W-Coin. Твой баланс: {balance} W-Coin\n'
        '✏️ Напиши сумму ставки ещё раз или выбери из кнопок.'
    )


def custom_stake_invalid(balance: int) -> str:
    return (
        '❌ Ставка должна быть больше 0.\n'
        f'💰 Твой баланс: {balance} W-Coin\n'
        '✏️ Напиши сумму ставки ещё раз.'
    )


def side_prompt(stake: int) -> str:
    return f'💵 Ставка: {stake} W-Coin\n🎯 Выберите сторону:'


COIN_SPIN_TEXT_1 = '🪙 Подбрасываю монетку…'
COIN_SPIN_TEXT_2 = '🌀 Монетка крутится…'

INSUFFICIENT = '❌ Недостаточно W-Coin на балансе.'
SELF_JOIN = '🙅 Нельзя присоединиться к своей игре.'
ALREADY_OPEN_GAME = '⏳ У тебя уже есть открытая игра — дождись соперника или подожди, пока она истечёт.'
GAME_UNAVAILABLE = '🕒 Игра уже недоступна.'
GAME_EXPIRED = '⌛ Время ожидания истекло — ставка возвращена.'
BAD_STAKE = '❓ Такой ставки нет.'


def game_created_text(mention: str, stake: int, side: str) -> str:
    title = 'Орла' if side == 'heads' else 'Решки'
    return f'🎲 {mention} ставит {stake} W-Coin на {title}. Ждём соперника! ⏳'


def game_result_text(result: str, winner_mention: str | None, stake: int) -> str:
    if result == 'edge':
        return f'😳 Монетка встала на ребро!\n💸 Оба игрока теряют по {stake} W-Coin.'
    title = 'Орёл' if result == 'heads' else 'Решка'
    return f'🪙 Монетка подброшена: {title}!\n🏆 Победил {winner_mention} и получил {stake} W-Coin 🎉'


def game_cancelled_text(stake: int) -> str:
    return f'⌛ Игра отменена: время ожидания истекло — ставка {stake} W-Coin возвращена.'


def bot_win_text(result: str, stake: int) -> str:
    title = 'Орёл' if result == 'heads' else 'Решка'
    return f'🪙 Монетка подброшена: {title}!\n🏆 Ты выиграл! +{stake} W-Coin 🎉'


def bot_lose_text(result: str, stake: int) -> str:
    title = 'Орёл' if result == 'heads' else 'Решка'
    return f'🪙 Монетка подброшена: {title}!\n💔 Ты проиграл. −{stake} W-Coin'


def bonus_text(mention: str, balance: int) -> str:
    return f'🎉 {mention}, +1 W-Coin за 10 сообщений! 💰 Баланс: {balance} W-Coin'


# --- переводы ---
TRANSFER_CHOOSE_METHOD = '💸 Кому перевести W-Coin? Выбери способ:'
TRANSFER_REPLY_PROMPT = (
    '↩️ Ответь (реплаем) на сообщение пользователя, указав сумму перевода, например: 50'
)
TRANSFER_MENTION_PROMPT = (
    '📝 Напиши в чат: /перевод @упоминание 50 — упоминание можно вставить через @, '
    'также подойдёт ссылка vk.com/id123 или id123.'
)
TRANSFER_MEMBERS_PROMPT = '👥 Выбери получателя:'
TRANSFER_NO_MEMBERS = '🤷 В беседе нет других участников для перевода.'
TRANSFER_MEMBERS_UNAVAILABLE = (
    '⚠️ Не удалось получить список участников (бот должен быть администратором беседы). '
    'Напиши: /перевод @упоминание 50'
)
TRANSFER_SELF = '🙅 Нельзя перевести W-Coin самому себе.'
TRANSFER_BAD_AMOUNT = '⚠️ Сумма перевода должна быть положительным числом.'


def transfer_amount_prompt(mention: str) -> str:
    return f'💸 Сколько W-Coin перевести {mention}? Напиши число в чат.'


def transfer_ok_text(from_mention: str, to_mention: str, amount: int) -> str:
    return f'✅ {from_mention} перевёл {amount} W-Coin → {to_mention}.'


def transfer_reply_no_target() -> str:
    return '↩️ Ответь (реплаем) на сообщение пользователя, указав сумму перевода, например: 50'


SIDE_AND_STAKE_HINT = '🎯 Выбери ставку и сторону в сообщении выше.'


# --- админ-панель ---
ADMIN_NO_ACCESS = '🚫 Нет доступа.'
ADMIN_MENU_TEXT = '🛠 Админ-панель W-Coin\nВыбери раздел:'
ADMIN_USER_PROMPT = ('🔎 Пришли ID, ссылку vk.com/id123 или vk.com/ник, ник '
                     'или упоминание пользователя.')
ADMIN_USER_BAD = ('🤔 Не понял, кто это. Пришли ID, ссылку vk.com/id123 или vk.com/ник, '
                  'ник или упоминание.')
ADMIN_PEER_PROMPT = (
    '📭 У пользователя пока нет кошельков. Пришли ID беседы (peer_id) числом, '
    'например 2000000001.'
)
ADMIN_PEER_BAD = '❌ Пришли числовой ID беседы (peer_id), например 2000000001.'
ADMIN_AMOUNT_BAD = '❌ Пришли сумму числом, например 50.'
ADMIN_SUB_INSUFFICIENT = '❌ Недостаточно W-Coin на балансе пользователя.'
ADMIN_GAMES_EMPTY = '🎮 Открытых игр нет.'
ADMIN_GAME_UNAVAILABLE = '🕒 Игра уже недоступна.'


def admin_user_card_text(mention: str, wallets: list) -> str:
    lines = [f'👤 {mention}']
    if wallets:
        lines.append('💰 Баланс по беседам:')
        for peer_id, balance in wallets:
            lines.append(f'• беседа {peer_id} — {balance} W-Coin')
    else:
        lines.append('📭 Кошельков пока нет (баланс 0 во всех беседах).')
    return '\n'.join(lines)


def admin_chats_prompt() -> str:
    return '🏠 Выбери беседу, в которой изменить баланс:'


def admin_amount_prompt(mention: str, peer_id: int, mode: str) -> str:
    verb = 'выдать' if mode == 'add' else 'списать'
    return f'💵 Сколько W-Coin {verb} пользователю {mention} в беседе {peer_id}? Напиши число.'


def admin_done_text(mention: str, peer_id: int, delta: int, balance: int) -> str:
    sign = '+' if delta >= 0 else '−'
    return (f'✅ {mention}: {sign}{abs(int(delta))} W-Coin в беседе {peer_id}. '
            f'Баланс: {balance} W-Coin')


def admin_game_cancelled_text(game_id: int, stake: int) -> str:
    return f'♻️ Игра #{game_id} отменена, ставка {stake} W-Coin возвращена создателю.'


def admin_balance_text(mention: str, balance: int, earned_today: int) -> str:
    return (f'💰 Баланс {mention} в этой беседе: {balance} W-Coin\n'
            f'📈 Заработано сегодня: {earned_today} W-Coin')


# --- пополнение баланса админом реплаем (!пополнить N) ---
TOPUP_NO_REPLY = '↩️ Ответь реплаем на сообщение игрока и напиши: !пополнить 50'
TOPUP_BAD_TARGET = '🤔 Ответь на сообщение игрока в этой беседе: !пополнить 50'


def topup_done_text(actor_mention: str, target_mention: str, amount: int,
                    balance: int) -> str:
    return (f'✅ {actor_mention} пополнил баланс {target_mention}: +{int(amount)} W-Coin. '
            f'💰 Баланс: {int(balance)} W-Coin')


# --- списание баланса админом реплаем (!списать N) ---
WRITEOFF_NO_REPLY = '↩️ Ответь реплаем на сообщение игрока и напиши: !списать 50'
WRITEOFF_BAD_TARGET = '🤔 Ответь на сообщение игрока в этой беседе: !списать 50'


def writeoff_done_text(actor_mention: str, target_mention: str, amount: int,
                       balance: int) -> str:
    return (f'✅ {actor_mention} списал {int(amount)} W-Coin с баланса {target_mention}. '
            f'💰 Баланс: {int(balance)} W-Coin')


def writeoff_insufficient_text(target_mention: str, balance: int) -> str:
    return (f'❌ Недостаточно W-Coin: у {target_mention} на балансе '
            f'{int(balance)} W-Coin, списание отменено.')


# --- админ-панель беседы (личные сообщения сообщества) ---
CA_OPENED_SNACK = '⚙️ Админ-панель открыта в личных сообщениях'
CA_DM_HINT_SNACK = '✉️ Напиши «админ» в личные сообщения сообщества'
CA_NO_ACCESS = '🚫 Нет доступа к админ-панели этой беседы.'
CA_OWNER_ONLY = '👑 Это действие доступно только владельцу беседы.'
CA_TARGET_NOT_ADMIN = '❌ Этот пользователь не администратор беседы.'
CA_CHAT_LIST = '🏠 Выбери беседу, которой хочешь управлять:'
CA_USER_PROMPT = ('🔎 Пришли ID, ссылку vk.com/id123 или vk.com/ник, ник '
                  'или упоминание пользователя.')
CA_USER_BAD = ('🤔 Не понял, кто это. Пришли ID, ссылку vk.com/id123 или vk.com/ник, '
               'ник или упоминание.')
CA_AMOUNT_BAD = '❌ Пришли сумму числом, например 50.'
CA_SUB_INSUFFICIENT = '❌ Недостаточно W-Coin на балансе пользователя.'
CA_CHANCE_BAD = '❌ Пришли целое число от 0 до 100, например 50.'
CA_ADMINS_EMPTY = '🤷 В этой беседе нет администраторов, кроме владельца.'
CA_EDGE_ON = 'включена (1%)'
CA_EDGE_OFF = 'отключена'


def ca_menu_text(peer_id: int, heads_chance: int, edge_enabled: bool) -> str:
    tails = 100 - int(heads_chance)
    edge = CA_EDGE_ON if edge_enabled else CA_EDGE_OFF
    return (
        f'⚙️ Админ-панель беседы {int(peer_id)}\n'
        f'🎲 Шанс орла: {int(heads_chance)}% · решка: {tails}%\n'
        f'🪙 Монетка на ребро: {edge}\n'
        'Выбери действие:'
    )


def ca_chance_prompt(heads_chance: int) -> str:
    return (
        f'🎲 Сейчас шанс орла: {int(heads_chance)}% (решка: {100 - int(heads_chance)}%).\n'
        'Пришли целое число от 0 до 100 — новый шанс орла (решка = 100 − орёл).'
    )


def ca_chance_done(peer_id: int, heads_chance: int) -> str:
    return (f'🎲 Шанс орла в беседе {int(peer_id)} изменён: '
            f'орёл {int(heads_chance)}% / решка {100 - int(heads_chance)}%')


def ca_balance_menu(peer_id: int) -> str:
    return f'💰 Баланс пользователя в беседе {int(peer_id)}\nВыбери действие:'


def ca_amount_prompt(mention: str, peer_id: int, mode: str) -> str:
    verb = 'выдать' if mode == 'add' else 'списать'
    return f'💵 Сколько W-Coin {verb} пользователю {mention} в беседе {int(peer_id)}? Напиши число.'


def ca_balance_done(mention: str, peer_id: int, delta: int, balance: int) -> str:
    sign = '+' if delta >= 0 else '−'
    return (f'✅ {mention}: {sign}{abs(int(delta))} W-Coin в беседе {int(peer_id)}. '
            f'Баланс: {int(balance)} W-Coin')


def ca_admins_text(peer_id: int) -> str:
    return (f'👑 Кому из администраторов беседы {int(peer_id)} открыть доступ к админ-панели?\n'
            'Нажми на имя: ✅ — доступ открыт, ⬜ — доступа нет.')


def ca_grant_done(peer_id: int, mention: str) -> str:
    return f'👑 Доступ к админ-панели беседы {int(peer_id)} открыт: {mention}.'


def ca_revoke_done(peer_id: int, mention: str) -> str:
    return f'🚫 Доступ к админ-панели беседы {int(peer_id)} закрыт: {mention}.'


def ca_delegate_notice(actor_mention: str, peer_id: int) -> str:
    return (f'👑 {actor_mention} открыл тебе доступ к админ-панели беседы {int(peer_id)}.\n'
            'Напиши «админ» в личные сообщения сообщества, чтобы открыть панель.')


def ca_chance_notice(actor_mention: str, peer_id: int, heads_chance: int) -> str:
    return (f'🎲 {actor_mention} изменил шанс орла в беседе {int(peer_id)}: '
            f'орёл {int(heads_chance)}% / решка {100 - int(heads_chance)}%.')


def ca_edge_notice(actor_mention: str, peer_id: int, enabled: bool) -> str:
    verb = 'включил' if enabled else 'отключил'
    return f'🪙 {actor_mention} {verb} монетку на ребро в беседе {int(peer_id)}.'


def ca_balance_notice(actor_mention: str, mention: str, peer_id: int,
                      delta: int, balance: int) -> str:
    sign = '+' if delta >= 0 else '−'
    return (f'💰 {actor_mention}: {sign}{abs(int(delta))} W-Coin → {mention} '
            f'в беседе {int(peer_id)}. Баланс: {int(balance)} W-Coin')
