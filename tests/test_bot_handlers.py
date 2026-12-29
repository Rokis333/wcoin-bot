# -*- coding: utf-8 -*-
"""Сценарные тесты обработчиков бота W-Coin (с поддельным VK API)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot import (  # noqa: E402
    Config,
    ConfigError,
    PERSONAL_ACTIONS,
    WCoinBot,
    _extract_message_id,
    load_config,
)
from game import COIN_SPIN_DELAY_SECONDS  # noqa: E402
from storage import Storage  # noqa: E402
from texts import (  # noqa: E402
    ADMIN_AMOUNT_BAD,
    ADMIN_GAMES_EMPTY,
    ADMIN_GAME_UNAVAILABLE,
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
    GAME_UNAVAILABLE,
    INSUFFICIENT,
    SELF_JOIN,
    GLOBAL_TOP_ALL_TIME_TITLE,
    GLOBAL_TOP_CHAT_ONLY_TEXT,
    GLOBAL_TOP_EMPTY_ALL_TIME,
    GLOBAL_TOP_EMPTY_WEEK,
    GLOBAL_TOP_WEEK_TITLE,
    TOP_CHAT_ONLY_TEXT,
    TOP_CHAT_TITLE,
    TOP_EMPTY_CHAT,
    CA_AMOUNT_BAD,
    CA_CHANCE_BAD,
    CA_CHAT_LIST,
    CA_DM_HINT_SNACK,
    CA_NO_ACCESS,
    CA_OPENED_SNACK,
    CA_OWNER_ONLY,
    CA_SUB_INSUFFICIENT,
    CA_USER_BAD,
    CA_USER_PROMPT,
    TOPUP_BAD_TARGET,
    TOPUP_NO_REPLY,
    WRITEOFF_BAD_TARGET,
    WRITEOFF_NO_REPLY,
    TRANSFER_BAD_AMOUNT,
    TRANSFER_CHOOSE_METHOD,
    TRANSFER_MEMBERS_PROMPT,
    TRANSFER_MEMBERS_UNAVAILABLE,
    TRANSFER_MENTION_PROMPT,
    TRANSFER_NO_MEMBERS,
    TRANSFER_REPLY_PROMPT,
    TRANSFER_SELF,
    WELCOME_HINT,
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
from vk_client import VkApiError  # noqa: E402

GROUP_ID = 555
CHAT_A = 2_000_000_001
CHAT_B = 2_000_000_002
USER_1 = 111
USER_2 = 222
USER_3 = 333
ADMIN_1 = 189872725
T0 = 1_767_268_800  # 2026-01-01 12:00 UTC = 15:00 МСК
DAY = '2026-01-01'


class FakeVk:
    def __init__(self, names=None):
        self.sent = []
        self.edits = []
        self.deleted = []
        self.event_answers = []
        self.names = dict(names or {})
        self.members = {}
        self.members_error = None
        self.roles = {}
        self.roles_error = None
        self.screen_names = {}
        self.fail_edits = False
        self.fail_send_to = set()
        self.history = []
        self._next_id = 500

    def send_message(self, peer_id, message, keyboard=None, attachment=None):
        if peer_id in self.fail_send_to:
            raise VkApiError('messages.send', {'error_code': 901, 'error_msg': 'privacy'})
        self._next_id += 1
        self.sent.append({'id': self._next_id, 'peer_id': peer_id, 'message': message,
                          'keyboard': keyboard, 'attachment': attachment})
        self.history.append({'kind': 'send', 'peer_id': peer_id, 'id': self._next_id,
                             'message': message, 'keyboard': keyboard})
        if int(peer_id) >= 2_000_000_000:
            # Как ВК на peer_ids: список объектов с conversation_message_id.
            return [{'peer_id': peer_id, 'message_id': 0,
                     'conversation_message_id': self._next_id}]
        return self._next_id

    def edit_message(self, peer_id, message_id, message, keyboard=None, attachment=None):
        if self.fail_edits:
            raise VkApiError('messages.edit', {'error_code': 100, 'error_msg': 'not found'})
        self.edits.append({'peer_id': peer_id, 'message_id': message_id, 'message': message,
                           'keyboard': keyboard, 'attachment': attachment})
        self.history.append({'kind': 'edit', 'peer_id': peer_id, 'id': message_id,
                             'message': message, 'keyboard': keyboard})
        return True

    def delete_message(self, peer_id, message_id):
        self.deleted.append((peer_id, message_id))
        return 1

    def send_message_event_answer(self, event_id, user_id, peer_id, event_data=None):
        self.event_answers.append({'event_id': event_id, 'user_id': user_id,
                                   'peer_id': peer_id, 'event_data': event_data})
        return 1

    def get_user_first_name(self, user_id):
        return self.names.get(user_id, '')

    def get_first_names(self, user_ids):
        return {u: self.names.get(u, '') for u in user_ids}

    def get_conversation_members(self, peer_id, count=200):
        if self.members_error is not None:
            raise self.members_error
        return self.members.get(peer_id, ([], {}))

    def get_conversation_roles(self, peer_id, limit=1000):
        if self.roles_error is not None:
            raise self.roles_error
        return dict(self.roles.get(peer_id, {}))

    def resolve_screen_name(self, screen_name):
        return self.screen_names.get(str(screen_name or '').strip().lstrip('@'))


class FakeRng:
    def __init__(self, values=()):
        self.values = list(values)
        self.calls = []

    def random(self):
        value = self.values.pop(0) if self.values else 0.1
        self.calls.append(value)
        return value


def msg_update(peer_id, user_id, text, reply_from=None, wrapped=True):
    message = {'id': 1, 'date': T0, 'peer_id': peer_id, 'from_id': user_id, 'text': text, 'out': 0}
    if reply_from is not None:
        message['reply_message'] = {'id': 2, 'from_id': reply_from, 'text': '...'}
    obj = {'message': message, 'client_info': {}} if wrapped else message
    return {'type': 'message_new', 'object': obj, 'group_id': GROUP_ID}


def cb_update(peer_id, user_id, payload, event_id='ev1', cmid=501):
    return {'type': 'message_event', 'object': {
        'event_id': event_id, 'user_id': user_id, 'peer_id': peer_id,
        'payload': json.dumps(payload, ensure_ascii=False),
        'conversation_message_id': cmid,
    }, 'group_id': GROUP_ID}


def keyboard_labels(keyboard_json):
    kb = json.loads(keyboard_json)
    return [btn['action']['label'] for row in kb['buttons'] for btn in row]


def keyboard_payloads(keyboard_json):
    kb = json.loads(keyboard_json)
    return [json.loads(btn['action']['payload']) for row in kb['buttons'] for btn in row]


class BotTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.now = T0
        self.db_path = Path(self._tmp.name) / 'wcoin.sqlite3'
        self.storage = Storage(self.db_path)
        self.addCleanup(self.storage.close)
        self.vk = FakeVk(names={USER_1: 'Иван', USER_2: 'Мария', USER_3: 'Олег'})
        self.rng = FakeRng()
        self.config = Config(token='test-token', group_id=GROUP_ID,
                             data_dir=Path(self._tmp.name), db_path=self.db_path)
        self.sleeps = []
        self.bot = WCoinBot(self.vk, self.storage, self.config, clock=lambda: self.now,
                            rng=self.rng, sleep=self.sleeps.append)

    def send(self, peer_id, user_id, text, reply_from=None):
        self.bot.handle_update(msg_update(peer_id, user_id, text, reply_from=reply_from))

    def click(self, peer_id, user_id, payload, cmid=None):
        """Нажатие кнопки: по умолчанию владелец — сам нажавший, cmid — последнее отправленное."""
        p = dict(payload)
        if p.get('c') in PERSONAL_ACTIONS and 'o' not in p:
            p['o'] = user_id
        if cmid is None:
            cmid = self.vk.sent[-1]['id'] if self.vk.sent else 501
        self.bot.handle_update(cb_update(peer_id, user_id, p, cmid=cmid))

    def last_snack(self):
        return (self.vk.event_answers[-1]['event_data'] or {}).get('text')

    def last_sent(self):
        return self.vk.sent[-1]

    def last_edit(self):
        return self.vk.edits[-1]

    def last_dm(self, peer_id):
        """Последнее сообщение/правка, отправленная в ЛС peer_id (для проверки панели)."""
        for item in reversed(self.vk.history):
            if item['peer_id'] == peer_id:
                return item
        return None

    def open_profile(self, peer_id=CHAT_A, user_id=USER_1):
        self.send(peer_id, user_id, '/коин')
        return self.last_sent()['id']

    def start_user_game(self, peer_id, creator, stake, side):
        """Возвращает (game_id, cmid сообщения-игры, последнее редактирование)."""
        m = self.open_profile(peer_id, creator)
        self.click(peer_id, creator, {'c': 'play', 'k': 'user'}, cmid=m)
        self.click(peer_id, creator, {'c': 'stake', 'k': 'user', 'a': stake}, cmid=m)
        self.click(peer_id, creator, {'c': 'side', 'k': 'user', 'a': stake, 's': side}, cmid=m)
        game_edit = self.last_edit()
        payload = keyboard_payloads(game_edit['keyboard'])[0]
        return payload['g'], m, game_edit


class ProfileTests(BotTestBase):
    def test_profile_command_in_chat(self):
        m = self.open_profile()
        sent = self.last_sent()
        self.assertEqual(sent['id'], m)
        self.assertEqual(sent['peer_id'], CHAT_A)
        self.assertEqual(sent['message'], profile_text('[id111|Иван]', 0, 0))
        self.assertIn('Привет, [id111|Иван]', sent['message'])
        labels = keyboard_labels(sent['keyboard'])
        self.assertEqual(labels, ['🎮 Сыграть с пользователем', '🤖 Сыграть с ботом',
                                  '💸 Отправить баланс пользователю'])
        payloads = keyboard_payloads(sent['keyboard'])
        self.assertEqual(payloads[0], {'c': 'play', 'k': 'user', 'o': USER_1})
        self.assertEqual(payloads[1], {'c': 'play', 'k': 'bot', 'o': USER_1})
        self.assertEqual(payloads[2], {'c': 'transfer', 'o': USER_1})
        self.assertEqual(self.storage.get_flow_message(CHAT_A, USER_1), sent['id'])
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())

    def test_profile_shows_balance_and_earned(self):
        self.storage.add_balance(CHAT_A, USER_1, 120)
        self.storage.add_earned(CHAT_A, USER_1, DAY, 7)
        self.send(CHAT_A, USER_1, '!монетка')
        self.assertEqual(self.last_sent()['message'], profile_text('[id111|Иван]', 120, 7))

    def test_profile_reuses_flow_message(self):
        self.send(CHAT_A, USER_1, '/коин')
        first_id = self.vk.sent[-1]['id']
        self.send(CHAT_A, USER_1, '/коин')
        self.assertEqual(len(self.vk.sent), 1, 'повторный /коин не шлёт новое сообщение')
        edit = self.last_edit()
        self.assertEqual(edit['message_id'], first_id)
        self.assertEqual(edit['message'], profile_text('[id111|Иван]', 0, 0))

    def test_profile_variants_without_slash_and_koiny(self):
        self.send(CHAT_A, USER_1, 'коин')
        self.assertEqual(self.last_sent()['message'], profile_text('[id111|Иван]', 0, 0))
        first_id = self.last_sent()['id']
        for text in ('коины', '/коины', '!коины', 'монетка'):
            self.send(CHAT_A, USER_1, text)
            edit = self.last_edit()
            self.assertEqual(edit['message_id'], first_id, text)
            self.assertEqual(edit['message'], profile_text('[id111|Иван]', 0, 0), text)
        self.assertEqual(len(self.vk.sent), 1, 'профиль остаётся в одном сообщении')
        self.assertEqual(self.bot.storage.get_balance(CHAT_A, USER_1), 0,
                         'команды профиля не считаются сообщением для бонуса')

    def _assert_invite_button(self, keyboard_json):
        self.assertIsNotNone(keyboard_json)
        kb = json.loads(keyboard_json)
        self.assertTrue(kb.get('inline'))
        self.assertEqual(len(kb['buttons']), 1)
        self.assertEqual(len(kb['buttons'][0]), 1)
        action = kb['buttons'][0][0]['action']
        self.assertEqual(action['type'], 'open_link')
        self.assertEqual(action['label'], 'Добавить бота в беседу')
        self.assertEqual(action['link'], f'https://vk.com/app6441755_-{GROUP_ID}')

    def test_profile_dialog_hint(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '/коин'))
        self.assertEqual(self.last_sent()['message'], DIALOG_HINT)
        self._assert_invite_button(self.last_sent()['keyboard'])

    def test_dialog_welcome(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'привет'))
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)
        self._assert_invite_button(self.last_sent()['keyboard'])

    def test_dialog_transfer_command_hint_has_invite_button(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '/перевод id222 50'))
        self.assertEqual(self.last_sent()['message'], DIALOG_HINT)
        self._assert_invite_button(self.last_sent()['keyboard'])

    def test_admin_menu_keeps_own_keyboard(self):
        self.bot.config = Config(token='test-token', group_id=GROUP_ID,
                                 data_dir=Path(self._tmp.name), db_path=self.db_path,
                                 admin_ids=(USER_1,))
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'админ'))
        labels = keyboard_labels(self.last_sent()['keyboard'])
        self.assertNotIn('Добавить бота в беседу', labels)
        self.assertIn('📊 Статистика', labels)

    def test_outgoing_message_ignored(self):
        update = msg_update(CHAT_A, USER_1, '/коин')
        update['object']['message']['out'] = 1
        self.bot.handle_update(update)
        self.assertEqual(self.vk.sent, [])

    def test_mention_fallback_name(self):
        self.assertEqual(user_mention(5, '  '), '[id5|Игрок]')
        self.assertEqual(user_mention(5, 'A]B|C'), '[id5|AB C]')

    def test_photos_attach(self):
        bot = WCoinBot(self.vk, self.storage, self.config, clock=lambda: self.now,
                       rng=self.rng, sleep=lambda s: None,
                       photos={'profile': 'photo-1_1', 'bet': 'photo-1_2'})
        bot.handle_update(msg_update(CHAT_A, USER_1, '/коин'))
        sent = self.vk.sent[-1]
        self.assertEqual(sent['attachment'], 'photo-1_1')
        bot.handle_update(cb_update(CHAT_A, USER_1, {'c': 'play', 'k': 'bot', 'o': USER_1},
                                   cmid=sent['id']))
        self.assertEqual(self.vk.edits[-1]['attachment'], 'photo-1_2')


class ButtonOwnerTests(BotTestBase):
    def test_foreign_click_is_ignored(self):
        m = self.open_profile()
        payload = keyboard_payloads(self.vk.sent[-1]['keyboard'])[1]  # «Сыграть с ботом» с o=USER_1
        self.click(CHAT_A, USER_2, payload, cmid=m)
        self.assertEqual(self.last_snack(), BTN_NOT_YOURS)
        self.assertEqual(self.vk.edits, [], 'чужое нажатие не меняет сообщение')
        self.assertEqual(len(self.vk.sent), 1, 'чужое нажатие не шлёт новых сообщений')
        self.assertIsNone(self.storage.get_flow_message(CHAT_A, USER_2))

    def test_owner_click_works(self):
        m = self.open_profile()
        payload = keyboard_payloads(self.vk.sent[-1]['keyboard'])[1]
        self.click(CHAT_A, USER_1, payload, cmid=m)
        self.assertEqual(self.last_snack(), '💵 Выберите ставку')
        self.assertEqual(self.last_edit()['message'], bet_prompt(0, 'bot'))
        self.assertEqual(self.last_edit()['message_id'], m)

    def test_button_without_owner_is_outdated(self):
        m = self.open_profile()
        self.bot.handle_update(cb_update(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m))
        self.assertEqual(self.last_snack(), BTN_OUTDATED)
        self.assertEqual(self.vk.edits, [])

    def test_missing_cmid_is_outdated(self):
        self.bot.handle_update(cb_update(CHAT_A, USER_1,
                                         {'c': 'play', 'k': 'bot', 'o': USER_1}, cmid=0))
        self.assertEqual(self.last_snack(), BTN_OUTDATED)
        self.assertEqual(self.vk.edits, [])

    def test_edit_failure_falls_back_to_new_message(self):
        m = self.open_profile()
        self.vk.fail_edits = True
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.assertEqual(len(self.vk.sent), 2, 'если cmid недоступен — шлём новое')
        new = self.last_sent()
        self.assertEqual(new['message'], bet_prompt(0, 'bot'))
        self.assertIn('50', keyboard_labels(new['keyboard']))
        self.assertEqual(self.storage.get_flow_message(CHAT_A, USER_1), new['id'])


class BotGameTests(BotTestBase):
    def test_win_flow_single_message(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.assertEqual(len(self.vk.sent), 1, 'этап ставки — редактирование того же сообщения')
        edit = self.last_edit()
        self.assertEqual(edit['message_id'], m)
        self.assertEqual(edit['message'], bet_prompt(100, 'bot'))
        labels = keyboard_labels(edit['keyboard'])
        self.assertIn('50', labels)
        self.assertIn('500', labels)
        self.assertIn('➡️ Ещё ставки', labels)
        self.assertNotIn('50 W-Coin', labels)
        payloads = keyboard_payloads(edit['keyboard'])
        self.assertIn({'c': 'stake', 'k': 'bot', 'a': 50, 'o': USER_1}, payloads)
        self.assertEqual(self.last_snack(), '💵 Выберите ставку')

        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': 50}, cmid=m)
        self.assertEqual(self.last_edit()['message'], side_prompt(50))
        self.assertEqual(self.last_edit()['message_id'], m)
        self.assertEqual(keyboard_labels(self.last_edit()['keyboard']), ['🦅 Орёл', '🪙 Решка'])
        self.assertEqual(self.last_snack(), '🎯 Выберите сторону')

        self.rng.values = [0.1]  # без ребра: 0.1 < 0.5 → орёл
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 50, 's': 'heads'}, cmid=m)

        self.assertEqual(self.last_snack(), '🏆 Ты выиграл +50 W-Coin')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 150)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 50)
        self.assertEqual(len(self.vk.sent), 1, 'весь сценарий — в одном сообщении')
        tail = self.vk.edits[-3:]
        self.assertEqual([e['message'] for e in tail],
                         [COIN_SPIN_TEXT_1, COIN_SPIN_TEXT_2, bot_win_text('heads', 50)])
        for e in tail[:-1]:
            self.assertEqual(e['message_id'], m)
            self.assertEqual(e['keyboard'], '')
        self.assertEqual(tail[-1]['message_id'], m)
        self.assertEqual(keyboard_labels(tail[-1]['keyboard']), ['🔄 Сыграть ещё раз'])
        self.assertEqual(keyboard_payloads(tail[-1]['keyboard']),
                         [{'c': 'again', 'k': 'bot', 'o': USER_1}])
        self.assertEqual(self.rng.calls, [0.1], 'в игре с ботом шанс «ребра» не разыгрывается')
        self.assertEqual(self.sleeps, [COIN_SPIN_DELAY_SECONDS, COIN_SPIN_DELAY_SECONDS],
                         'монетка крутится дольше: пауза между кадрами 1,5 с')
        self.assertGreaterEqual(COIN_SPIN_DELAY_SECONDS, 1.2)
        self.assertIn((CHAT_A, m, T0 + 60), self.storage.pending_deletions())

    def test_lose_flow(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': 20}, cmid=m)
        self.rng.values = [0.9]  # 0.9 → решка
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 20, 's': 'heads'}, cmid=m)
        self.assertEqual(self.last_snack(), '💔 Ты проиграл −20 W-Coin')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 80)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 0)
        self.assertEqual(self.last_edit()['message'], bot_lose_text('tails', 20))

    def test_insufficient_balance(self):
        self.storage.add_balance(CHAT_A, USER_1, 10)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': 50}, cmid=m)
        self.assertEqual(self.last_snack(), INSUFFICIENT)
        self.assertEqual(self.vk.edits, [])
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 50, 's': 'heads'}, cmid=m)
        self.assertEqual(self.last_snack(), INSUFFICIENT)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 10)
        self.assertEqual(self.vk.edits, [])

    def test_stakes_second_page(self):
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'stakes', 'k': 'user', 'p': 1}, cmid=m)
        labels = keyboard_labels(self.last_edit()['keyboard'])
        self.assertIn('50000', labels)
        self.assertIn('⬅️ Назад', labels)
        self.assertIn('✏️ Своя ставка', labels)
        self.assertNotIn('1', labels)
        self.click(CHAT_A, USER_1, {'c': 'stakes', 'k': 'user', 'p': 0}, cmid=m)
        labels = keyboard_labels(self.last_edit()['keyboard'])
        self.assertIn('1', labels)
        self.assertIn('➡️ Ещё ставки', labels)
        self.assertIn('✏️ Своя ставка', labels)

    def test_bad_payload_ignored(self):
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': 3}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 50, 's': 'side'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'unknown'}, cmid=m)
        self.assertEqual(self.vk.edits, [])
        self.assertEqual(self.vk.sent[-1]['id'], m)
        self.assertEqual(len(self.vk.sent), 1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)


class CustomStakeTests(BotTestBase):
    """Своя ставка: кнопка «✏️ Своя ставка», ввод суммы числом, баланс в окне."""

    def test_custom_stake_bot_flow(self):
        self.storage.add_balance(CHAT_A, USER_1, 1000)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], bet_prompt(1000, 'bot'))
        labels = keyboard_labels(self.last_edit()['keyboard'])
        self.assertIn('✏️ Своя ставка', labels)
        self.assertIn({'c': 'custom', 'k': 'bot', 'o': USER_1},
                      keyboard_payloads(self.last_edit()['keyboard']))
        self.click(CHAT_A, USER_1, {'c': 'custom', 'k': 'bot'}, cmid=m)
        self.assertEqual(self.last_snack(), '✏️ Введи сумму ставки')
        self.assertEqual(self.last_edit()['message'], custom_stake_prompt(1000))
        self.assertEqual(self.last_edit()['message_id'], m)
        self.assertEqual(keyboard_labels(self.last_edit()['keyboard']), ['⬅️ Назад'])
        self.send(CHAT_A, USER_1, '777')
        self.assertEqual(self.last_edit()['message'], side_prompt(777))
        self.assertEqual(self.last_edit()['message_id'], m)
        self.assertIn({'c': 'side', 'k': 'bot', 'a': 777, 's': 'heads', 'o': USER_1},
                      keyboard_payloads(self.last_edit()['keyboard']))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 1000,
                         'до выбора стороны ставка ещё не списана')
        self.rng.values = [0.1]  # орёл
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 777, 's': 'heads'}, cmid=m)
        self.assertEqual(self.last_snack(), '🏆 Ты выиграл +777 W-Coin')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 1777)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 777)

    def test_custom_stake_user_game(self):
        self.storage.add_balance(CHAT_A, USER_1, 500)
        self.storage.add_balance(CHAT_A, USER_2, 500)
        m = self.open_profile(CHAT_A, USER_1)
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'user'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], bet_prompt(500, 'user'))
        self.click(CHAT_A, USER_1, {'c': 'custom', 'k': 'user'}, cmid=m)
        self.send(CHAT_A, USER_1, '123')
        self.assertEqual(self.last_edit()['message'], side_prompt(123))
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'user', 'a': 123, 's': 'tails'}, cmid=m)
        self.assertEqual(self.last_snack(), '🎲 Игра создана — ждём соперника!')
        edit = self.last_edit()
        self.assertIn('123 W-Coin', edit['message'])
        gid = keyboard_payloads(edit['keyboard'])[0]['g']
        self.assertEqual(int(self.storage.get_game(gid)['stake']), 123)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 377)

    def test_custom_stake_insufficient_retry(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'custom', 'k': 'bot'}, cmid=m)
        self.send(CHAT_A, USER_1, '500')
        self.assertEqual(self.last_edit()['message'], custom_stake_error(100))
        self.assertIn('1', keyboard_labels(self.last_edit()['keyboard']))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        # ожидание суммы не сброшено: можно сразу ввести другую
        self.send(CHAT_A, USER_1, '50')
        self.assertEqual(self.last_edit()['message'], side_prompt(50))

    def test_custom_stake_zero_and_non_number(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'custom', 'k': 'bot'}, cmid=m)
        self.send(CHAT_A, USER_1, '0')
        self.assertEqual(self.last_edit()['message'], custom_stake_invalid(100))
        self.send(CHAT_A, USER_1, 'привет')
        self.send(CHAT_A, USER_1, '20')
        self.assertEqual(self.last_edit()['message'], side_prompt(20))

    def test_custom_stake_back_clears_pending(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'custom', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'stakes', 'k': 'bot', 'p': 0}, cmid=m)
        self.assertEqual(self.last_edit()['message'], bet_prompt(100, 'bot'))
        self.send(CHAT_A, USER_1, '77')
        self.assertNotEqual(self.last_edit()['message'], side_prompt(77))

    def test_custom_button_foreign_and_forged_side(self):
        self.storage.add_balance(CHAT_A, USER_1, 10)
        m = self.open_profile()
        self.click(CHAT_A, USER_2, {'c': 'custom', 'k': 'bot', 'o': USER_1}, cmid=m)
        self.assertEqual(self.last_snack(), BTN_NOT_YOURS)
        self.assertEqual(self.vk.edits, [])
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 999, 's': 'heads'}, cmid=m)
        self.assertEqual(self.last_snack(), INSUFFICIENT)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 10)


class UserGameTests(BotTestBase):
    def test_create_and_join_creator_wins(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 100)
        gid, m, game_msg = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        self.assertEqual(self.last_snack(), '🎲 Игра создана — ждём соперника!')
        self.assertEqual(game_msg['message_id'], m)
        self.assertEqual(game_msg['message'], game_created_text('[id111|Иван]', 50, 'heads'))
        self.assertEqual(keyboard_labels(game_msg['keyboard']), ['🤝 Присоединиться'])
        self.assertEqual(keyboard_payloads(game_msg['keyboard']), [{'c': 'join', 'g': gid}],
                         'кнопка «Присоединиться» публичная, без владельца')
        self.assertEqual(self.storage.get_game(gid)['message_id'], m)
        self.assertIsNone(self.storage.get_flow_message(CHAT_A, USER_1))
        self.assertIn((CHAT_A, m, T0 + 60), self.storage.pending_deletions(),
                      'сообщение игры удаляется через минуту, если никто не нажал')

        self.rng.values = [0.5, 0.1]  # не ребро; 0.1 → орёл
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.last_snack(), '💔 Ты проиграл −50 W-Coin')
        game = self.storage.get_game(gid)
        self.assertEqual(game['status'], 'finished')
        self.assertEqual(game['result'], 'heads')
        self.assertEqual(game['winner_id'], USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 150)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 50)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 50)
        edit = self.last_edit()
        self.assertEqual(edit['message_id'], m)
        self.assertEqual(keyboard_labels(edit['keyboard']), ['🔄 Сыграть ещё раз'])
        self.assertEqual(keyboard_payloads(edit['keyboard']),
                         [{'c': 'again', 'k': 'user', 'o': USER_1}])
        self.assertEqual(edit['message'],
                         game_result_text('heads', user_mention(USER_1, 'Иван'), 50))
        self.assertIn((CHAT_A, m, T0 + 60), self.storage.pending_deletions())

    def test_join_opponent_wins(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.rng.values = [0.5, 0.9]  # 0.9 → решка
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.last_snack(), '🏆 Ты выиграл +50 W-Coin!')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 150)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_2, DAY), 50)
        self.assertEqual(self.last_edit()['message'],
                         game_result_text('tails', user_mention(USER_2, 'Мария'), 50))

    def test_join_edge_burns_both_stakes(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.rng.values = [0.005, 0.2]  # 0.005 < 0.01 → ребро
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.last_snack(), '😳 Монетка встала на ребро! Ставки сгорели.')
        game = self.storage.get_game(gid)
        self.assertEqual(game['status'], 'finished')
        self.assertEqual(game['result'], 'edge')
        self.assertIsNone(game['winner_id'])
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 50)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 0)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_2, DAY), 0)
        self.assertEqual(self.last_edit()['message'], game_result_text('edge', None, 50))

    def test_creator_cannot_join_own_game(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.click(CHAT_A, USER_1, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.last_snack(), SELF_JOIN)
        self.assertEqual(self.storage.get_game(gid)['status'], 'open')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)

    def test_join_insufficient_keeps_game_open(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.last_snack(), INSUFFICIENT)
        self.assertEqual(self.storage.get_game(gid)['status'], 'open')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)

    def test_join_other_chat_game_unavailable(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_B, USER_2, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.click(CHAT_B, USER_2, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.last_snack(), GAME_UNAVAILABLE)
        self.assertEqual(self.storage.get_game(gid)['status'], 'open')
        self.assertEqual(self.storage.get_balance(CHAT_B, USER_2), 100)

    def test_join_unknown_game(self):
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': 99999})
        self.assertEqual(self.last_snack(), GAME_UNAVAILABLE)

    def test_second_open_game_blocked(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        m2 = self.open_profile()
        self.assertNotEqual(m2, m)
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'user'}, cmid=m2)
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'user', 'a': 50}, cmid=m2)
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'user', 'a': 50, 's': 'tails'}, cmid=m2)
        self.assertEqual(self.last_snack(), ALREADY_OPEN_GAME)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        row = self.storage._conn.execute('SELECT COUNT(*) AS n FROM games').fetchone()
        self.assertEqual(row['n'], 1)
        self.assertEqual(self.storage.get_game(gid)['side'], 'heads')

    def test_create_game_insufficient_balance(self):
        self.storage.add_balance(CHAT_A, USER_1, 10)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'user', 'a': 50, 's': 'heads'}, cmid=m)
        self.assertEqual(self.last_snack(), INSUFFICIENT)
        self.assertEqual(self.vk.edits, [])
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 10)

    def test_expired_game_refunded_and_closed(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        self.now = T0 + 601
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=m)
        self.assertEqual(self.storage.get_game(gid)['status'], 'cancelled')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 0)
        self.assertEqual(self.last_snack(), GAME_UNAVAILABLE)
        edits = [e for e in self.vk.edits if e['message_id'] == m]
        self.assertTrue(edits)
        self.assertEqual(edits[-1]['message'], game_cancelled_text(50))
        self.assertEqual(edits[-1]['keyboard'], '')
        self.assertIn((CHAT_A, m, self.now + 60), self.storage.pending_deletions())

    def test_expired_game_closed_on_any_activity(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.now = T0 + 700
        self.send(CHAT_A, USER_2, '/коин')
        self.assertEqual(self.storage.get_game(gid)['status'], 'cancelled')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        self.assertTrue(any(e['message_id'] == m and e['message'] == game_cancelled_text(50)
                            for e in self.vk.edits))

    def test_game_within_ttl_stays_open(self):
        self.bot.config.autodelete_seconds = 0  # проверяем сам TTL игры без автоудаления
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.now = T0 + 599
        self.send(CHAT_A, USER_2, '/коин')
        self.assertEqual(self.storage.get_game(gid)['status'], 'open')

    def test_open_game_message_autodelete_cancels_and_refunds(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        self.assertIn((CHAT_A, m, T0 + 60), self.storage.pending_deletions())
        self.now = T0 + 60
        self.assertEqual(self.bot.process_deletions(), 1)
        self.assertEqual(self.vk.deleted, [(CHAT_A, m)])
        self.assertEqual(self.storage.get_game(gid)['status'], 'cancelled')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        self.assertEqual(self.storage.pending_deletions(), [])


class AutoDeleteTests(BotTestBase):
    def test_deletion_after_ttl(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': 50}, cmid=m)
        self.rng.values = [0.1]
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 50, 's': 'heads'}, cmid=m)
        self.assertIn((CHAT_A, m, T0 + 60), self.storage.pending_deletions())

        self.now = T0 + 59
        self.assertEqual(self.bot.process_deletions(), 0)
        self.assertEqual(self.vk.deleted, [])

        self.now = T0 + 60
        self.assertEqual(self.bot.process_deletions(), 1)
        self.assertEqual(self.vk.deleted, [(CHAT_A, m)])
        self.assertIsNone(self.storage.get_flow_message(CHAT_A, USER_1))
        self.assertEqual(self.storage.pending_deletions(), [])

    def test_expired_game_message_deleted(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.now = T0 + 601
        self.send(CHAT_A, USER_2, '/коин')  # закрывает просроченную игру и планирует удаление
        self.now = T0 + 661
        self.bot.process_deletions()
        self.assertIn((CHAT_A, m), self.vk.deleted)

    def test_bonus_message_scheduled_for_deletion(self):
        for i in range(1, 11):
            self.send(CHAT_A, USER_1, f'сообщение {i}')
        bonus = self.last_sent()
        self.assertEqual(bonus['message'], bonus_text('[id111|Иван]', 1))
        self.assertIn((CHAT_A, bonus['id'], T0 + 60), self.storage.pending_deletions())

    def test_autodelete_disabled(self):
        self.bot.config = Config(token='test-token', group_id=GROUP_ID,
                                 data_dir=Path(self._tmp.name), db_path=self.db_path,
                                 autodelete_seconds=0)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.assertEqual(self.storage.pending_deletions(), [])

    def test_untouched_profile_message_deleted_after_minute(self):
        m = self.open_profile()
        self.assertIn((CHAT_A, m, T0 + 60), self.storage.pending_deletions())
        self.now = T0 + 59
        self.assertEqual(self.bot.process_deletions(), 0)
        self.assertEqual(self.vk.deleted, [])
        self.now = T0 + 60
        self.assertEqual(self.bot.process_deletions(), 1)
        self.assertEqual(self.vk.deleted, [(CHAT_A, m)])
        self.assertIsNone(self.storage.get_flow_message(CHAT_A, USER_1))

    def test_activity_extends_lifetime(self):
        m = self.open_profile()
        self.now = T0 + 40
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.assertIn((CHAT_A, m, T0 + 40 + 60), self.storage.pending_deletions())
        self.now = T0 + 65  # старый срок истёк бы, но активность продлила жизнь
        self.assertEqual(self.bot.process_deletions(), 0)
        self.now = T0 + 100
        self.assertEqual(self.bot.process_deletions(), 1)
        self.assertEqual(self.vk.deleted, [(CHAT_A, m)])


class TopTests(BotTestBase):
    def test_top_empty_chat(self):
        self.send(CHAT_A, USER_1, '/топ коин')
        sent = self.last_sent()
        self.assertEqual(sent['message'], TOP_EMPTY_CHAT)
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())

    def test_top_empty_global(self):
        self.send(CHAT_A, USER_1, '!топ коин общий')
        expected = '\n'.join([
            GLOBAL_TOP_ALL_TIME_TITLE,
            GLOBAL_TOP_EMPTY_ALL_TIME,
            '',
            GLOBAL_TOP_WEEK_TITLE,
            GLOBAL_TOP_EMPTY_WEEK,
        ])
        self.assertEqual(self.last_sent()['message'], expected)

    def test_top_chat_all_time(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 250)
        self.storage.add_balance(CHAT_A, USER_3, 50)
        self.storage.add_balance(CHAT_B, USER_1, 999)  # другая беседа не влияет на топ чата
        self.send(CHAT_A, USER_3, '/топ коин')
        sent = self.last_sent()
        expected = '\n'.join([
            TOP_CHAT_TITLE,
            top_line(1, '[id222|Мария]', 250),
            top_line(2, '[id111|Иван]', 100),
            top_line(3, '[id333|Олег]', 50),
        ])
        self.assertEqual(sent['message'], expected)
        self.assertIn('🏆 1. [id222|Мария] — 250 W-Coin', sent['message'])
        self.assertIn('🥈 2. [id111|Иван] — 100 W-Coin', sent['message'])
        self.assertIn('🥉 3. [id333|Олег] — 50 W-Coin', sent['message'])
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())

    def test_top_global_sums_all_chats_and_week(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 250)
        self.storage.add_balance(CHAT_B, USER_1, 999)
        self.storage.add_balance(CHAT_B, USER_3, 50)
        # Недельный срез — по earned за последние 7 дней (сегодня T0 = 2026-01-01).
        self.storage.add_earned(CHAT_A, USER_2, DAY, 15)
        self.storage.add_earned(CHAT_B, USER_3, DAY, 40)
        self.storage.add_earned(CHAT_A, USER_1, '2025-12-20', 500)  # старше недели
        self.send(CHAT_A, USER_2, '!топ коин общий')
        expected = '\n'.join([
            GLOBAL_TOP_ALL_TIME_TITLE,
            '🏆 1. [id111|Иван] — 1099 W-Coin',
            '🥈 2. [id222|Мария] — 250 W-Coin',
            '🥉 3. [id333|Олег] — 50 W-Coin',
            '',
            GLOBAL_TOP_WEEK_TITLE,
            '🏆 1. [id333|Олег] — 40 W-Coin',
            '🥈 2. [id222|Мария] — 15 W-Coin',
        ])
        self.assertEqual(self.last_sent()['message'], expected)

    def test_global_top_command_variants(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        for text in ('/общий коин', '!общий коин', 'общий коин', '/общий топ коин'):
            self.vk.sent.clear()
            self.send(CHAT_A, USER_1, text)
            self.assertEqual(self.last_sent()['message'], '\n'.join([
                GLOBAL_TOP_ALL_TIME_TITLE,
                '🏆 1. [id111|Иван] — 100 W-Coin',
                '',
                GLOBAL_TOP_WEEK_TITLE,
                GLOBAL_TOP_EMPTY_WEEK,
            ]), text)

    def test_global_top_in_dialog_hint(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '!общий коин'))
        self.assertEqual(self.last_sent()['message'], GLOBAL_TOP_CHAT_ONLY_TEXT)

    def test_top_in_dialog_hint(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '/топ коин'))
        self.assertEqual(self.last_sent()['message'], TOP_CHAT_ONLY_TEXT)

    def test_top_ignores_zero_balances(self):
        self.storage.add_balance(CHAT_A, USER_1, 10)
        self.storage.add_balance(CHAT_A, USER_2, 0)
        self.send(CHAT_A, USER_1, '/топ коин')
        text = self.last_sent()['message']
        self.assertIn('[id111|Иван]', text)
        self.assertNotIn('[id222|Мария]', text)

    def test_top_does_not_trigger_other_text(self):
        for text in ('/топ 5', '/топ', '/топ общий'):
            self.send(CHAT_A, USER_1, text)
        self.assertEqual(self.vk.sent, [])
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)


class ExtractMessageIdTests(unittest.TestCase):
    def test_peer_ids_response(self):
        self.assertEqual(_extract_message_id(
            [{'peer_id': 2000000001, 'message_id': 0, 'conversation_message_id': 59789}]), 59789)

    def test_zero_is_none(self):
        self.assertIsNone(_extract_message_id(0))

    def test_int(self):
        self.assertEqual(_extract_message_id(10), 10)

    def test_dict(self):
        self.assertEqual(_extract_message_id({'message_id': 5}), 5)
        self.assertIsNone(_extract_message_id({'message_id': 0}))

    def test_garbage(self):
        self.assertIsNone(_extract_message_id(None))
        self.assertIsNone(_extract_message_id([]))
        self.assertIsNone(_extract_message_id(True))


class BonusTests(BotTestBase):
    def test_bonus_after_ten_messages(self):
        for i in range(1, 10):
            self.send(CHAT_A, USER_1, f'сообщение {i}')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)
        self.assertEqual(self.vk.sent, [])
        self.send(CHAT_A, USER_1, 'сообщение 10')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 1)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 1)
        self.assertEqual(self.last_sent()['message'], bonus_text('[id111|Иван]', 1))
        for i in range(1, 10):
            self.send(CHAT_A, USER_1, f'второй {i}')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 1)

    def test_bonus_separate_per_chat(self):
        for i in range(1, 10):
            self.send(CHAT_A, USER_1, f'a{i}')
            self.send(CHAT_B, USER_1, f'b{i}')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)
        self.assertEqual(self.storage.get_balance(CHAT_B, USER_1), 0)
        self.send(CHAT_A, USER_1, 'a10')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 1)
        self.assertEqual(self.storage.get_balance(CHAT_B, USER_1), 0)

    def test_commands_and_short_not_counted(self):
        for i in range(12):
            self.send(CHAT_A, USER_1, '/коин')
            self.send(CHAT_A, USER_1, 'а')
            self.send(CHAT_A, USER_1, '   ')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)
        self.assertFalse(any('за 10 сообщений' in m['message'] for m in self.vk.sent))

    def test_duplicate_text_not_counted(self):
        for _ in range(15):
            self.send(CHAT_A, USER_1, 'одинаковый текст')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)
        self.assertFalse(any('за 10 сообщений' in m['message'] for m in self.vk.sent))

    def test_pending_transfer_amount_not_counted(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.vk.members[CHAT_A] = ([USER_1, USER_2], {USER_2: 'Мария'})
        for i in range(1, 9):
            self.send(CHAT_A, USER_1, f'болтовня {i}')
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'members'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trto', 'u': USER_2}, cmid=m)
        self.send(CHAT_A, USER_1, '25')  # это сумма перевода, а не сообщение для бонуса
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 25)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 75)
        self.assertEqual(self.storage.get_earned(CHAT_A, USER_1, DAY), 0)


class TransferTests(BotTestBase):
    def test_command_mention(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, USER_1, '/перевод [id222|Мария] 30')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 70)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 30)
        sent = self.last_sent()
        self.assertEqual(sent['message'],
                         transfer_ok_text('[id111|Иван]', '[id222|Мария]', 30))
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())

    def test_command_link(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, USER_1, '!перевод https://vk.com/id222 10')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 10)

    def test_command_insufficient(self):
        self.storage.add_balance(CHAT_A, USER_1, 5)
        self.send(CHAT_A, USER_1, '/перевод id222 10')
        self.assertEqual(self.last_sent()['message'], INSUFFICIENT)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 5)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 0)

    def test_command_self(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, USER_1, '/перевод id111 10')
        self.assertEqual(self.last_sent()['message'], TRANSFER_SELF)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)

    def test_command_zero_amount(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, USER_1, '/перевод id222 0')
        self.assertEqual(self.last_sent()['message'], TRANSFER_BAD_AMOUNT)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)

    def test_transfer_button_shows_methods(self):
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        edit = self.last_edit()
        self.assertEqual(edit['message'], TRANSFER_CHOOSE_METHOD)
        self.assertEqual(edit['message_id'], m)
        self.assertEqual(keyboard_labels(edit['keyboard']),
                         ['↩️ Ответить на сообщение', '📝 Упомянуть', '👥 Выбрать из участников'])
        self.assertEqual(keyboard_payloads(edit['keyboard'])[0],
                         {'c': 'trm', 'm': 'reply', 'o': USER_1})
        self.assertEqual(self.last_snack(), '💸 Выберите способ')

    def test_method_mention_prompt(self):
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'mention'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], TRANSFER_MENTION_PROMPT)

    def test_method_reply(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'reply'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], TRANSFER_REPLY_PROMPT)
        self.send(CHAT_A, USER_1, '15', reply_from=USER_2)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 85)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 15)
        self.assertEqual(self.last_edit()['message'],
                         transfer_ok_text('[id111|Иван]', '[id222|Мария]', 15))

    def test_method_reply_without_target(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'reply'}, cmid=m)
        self.send(CHAT_A, USER_1, '15')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        self.assertEqual(self.last_edit()['message'], transfer_reply_no_target())
        self.send(CHAT_A, USER_2, '15')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)

    def test_method_reply_to_self(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'reply'}, cmid=m)
        self.send(CHAT_A, USER_1, '15', reply_from=USER_1)
        self.assertEqual(self.last_edit()['message'], TRANSFER_SELF)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)

    def test_method_members_full_flow(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.vk.members[CHAT_A] = ([USER_1, USER_2, USER_3],
                                   {USER_1: 'Иван', USER_2: 'Мария', USER_3: 'Олег'})
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'members'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], TRANSFER_MEMBERS_PROMPT)
        self.assertEqual(keyboard_labels(self.last_edit()['keyboard']), ['Мария', 'Олег'])
        self.assertEqual(keyboard_payloads(self.last_edit()['keyboard'])[1],
                         {'c': 'trto', 'u': USER_3, 'o': USER_1})

        self.click(CHAT_A, USER_1, {'c': 'trto', 'u': USER_2}, cmid=m)
        self.assertEqual(self.last_edit()['message'], transfer_amount_prompt('[id222|Мария]'))
        self.assertEqual(self.last_snack(), '✍️ Напиши сумму числом в чат')
        self.send(CHAT_A, USER_1, '25')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 75)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 25)
        self.assertEqual(self.last_edit()['message'],
                         transfer_ok_text('[id111|Иван]', '[id222|Мария]', 25))

    def test_method_members_self_target(self):
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trto', 'u': USER_1}, cmid=m)
        self.assertEqual(self.last_snack(), TRANSFER_SELF)
        self.assertNotIn((CHAT_A, USER_1), self.bot._pending)

    def test_method_members_unavailable(self):
        self.vk.members_error = VkApiError('messages.getConversationMembers',
                                           {'error_code': 917, 'error_msg': "Can't"})
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'members'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], TRANSFER_MEMBERS_UNAVAILABLE)

    def test_method_members_empty(self):
        self.vk.members[CHAT_A] = ([USER_1], {USER_1: 'Иван'})
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trm', 'm': 'members'}, cmid=m)
        self.assertEqual(self.last_edit()['message'], TRANSFER_NO_MEMBERS)

    def test_bad_amount_in_pending(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trto', 'u': USER_2}, cmid=m)
        self.send(CHAT_A, USER_1, 'много')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 0)

    def test_pending_expires(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        m = self.open_profile()
        self.click(CHAT_A, USER_1, {'c': 'transfer'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'trto', 'u': USER_2}, cmid=m)
        self.now = T0 + 301
        self.send(CHAT_A, USER_1, '25')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 0)


class AdminPanelTests(BotTestBase):
    def setUp(self):
        super().setUp()
        self.bot.config = Config(token='test-token', group_id=GROUP_ID,
                                 data_dir=Path(self._tmp.name), db_path=self.db_path,
                                 admin_ids=(USER_1,))

    def test_admin_menu_in_dialog(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'админ'))
        sent = self.last_sent()
        self.assertEqual(sent['message'], ADMIN_MENU_TEXT)
        self.assertEqual(keyboard_labels(sent['keyboard']),
                         ['📊 Статистика', '👤 Пользователь', '🎮 Открытые игры'])
        self.assertEqual(keyboard_payloads(sent['keyboard'])[0], {'c': 'adm', 'a': 'stats'})

    def test_non_admin_does_not_get_menu(self):
        self.bot.handle_update(msg_update(GROUP_ID, USER_2, 'админ'))
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)

    def test_non_admin_callback_denied(self):
        self.click(GROUP_ID, USER_2, {'c': 'adm', 'a': 'stats'})
        self.assertEqual(self.last_snack(), ADMIN_NO_ACCESS)
        self.assertEqual(self.vk.sent, [])

    def test_back_to_menu(self):
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'menu'})
        self.assertEqual(self.last_sent()['message'], ADMIN_MENU_TEXT)
        self.assertIn('keyboard', self.last_sent())

    def test_stats_callback(self):
        self.storage.add_balance(CHAT_A, USER_1, 200)
        self.storage.add_balance(CHAT_A, USER_2, 40)
        self.storage.add_balance(CHAT_B, USER_2, 10)
        self.storage.add_earned(CHAT_A, USER_2, DAY, 5)
        self.storage.create_game(CHAT_A, USER_1, 'heads', 50, T0)
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'stats'})
        text = self.last_sent()['message']
        self.assertIn('Пользователей: 2', text)
        self.assertIn('Бесед: 2', text)
        self.assertIn('Суммарный баланс: 200 W-Coin', text)
        self.assertIn('Заработано сегодня: 5 W-Coin', text)
        self.assertIn('Игр всего: 1 (открытых 1, завершённых 0, отменённых 0)', text)
        self.assertIn('1. [id111|Иван] — 150 W-Coin', text)
        self.assertIn('2. [id222|Мария] — 50 W-Coin', text)

    def test_find_user_add_and_sub(self):
        self.storage.add_balance(CHAT_A, USER_2, 25)
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'user'})
        self.assertEqual(self.last_sent()['message'], ADMIN_USER_PROMPT)
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'не пойми что'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'], ADMIN_USER_BAD)
        self.assertEqual(len(self.vk.sent), 1, 'панель — одно редактируемое сообщение')

        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'https://vk.com/id222'))
        dm = self.last_dm(GROUP_ID)
        self.assertEqual(dm['message'], admin_user_card_text('[id222|Мария]', [(CHAT_A, 25)]))
        self.assertEqual(keyboard_labels(dm['keyboard']),
                         ['➕ Выдать', '➖ Списать', '⬅️ Назад'])

        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'add', 'u': USER_2})
        dm = self.last_dm(GROUP_ID)
        self.assertEqual(dm['message'], admin_chats_prompt())
        self.assertEqual(keyboard_labels(dm['keyboard']),
                         [f'Беседа {CHAT_A} · 25 W-Coin', '⬅️ Назад'])
        payload = keyboard_payloads(dm['keyboard'])[0]
        self.assertEqual(payload, {'c': 'adm', 'a': 'peer', 'u': USER_2,
                                   'p': CHAT_A, 'm': 'add'})
        self.click(GROUP_ID, USER_1, payload)
        dm = self.last_dm(GROUP_ID)
        self.assertEqual(dm['message'], admin_amount_prompt('[id222|Мария]', CHAT_A, 'add'))
        self.assertIn('⬅️ Назад', keyboard_labels(dm['keyboard']))
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'пятьдесят'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         ADMIN_AMOUNT_BAD + '\n\n' + admin_amount_prompt(
                             '[id222|Мария]', CHAT_A, 'add'))
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '50'))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 75)
        dm = self.last_dm(GROUP_ID)
        self.assertEqual(dm['message'], admin_done_text('[id222|Мария]', CHAT_A, 50, 75))
        self.assertEqual(len(self.vk.sent), 1, 'панель — одно редактируемое сообщение')

        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'sub', 'u': USER_2})
        payload = keyboard_payloads(self.last_dm(GROUP_ID)['keyboard'])[0]
        self.assertEqual(payload['m'], 'sub')
        self.click(GROUP_ID, USER_1, payload)
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '30'))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 45)
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         admin_done_text('[id222|Мария]', CHAT_A, -30, 45))

        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'sub', 'u': USER_2})
        payload = keyboard_payloads(self.last_dm(GROUP_ID)['keyboard'])[0]
        self.click(GROUP_ID, USER_1, payload)
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '100'))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 45)
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         ADMIN_SUB_INSUFFICIENT + '\n\n' + admin_amount_prompt(
                             '[id222|Мария]', CHAT_A, 'sub'))

    def test_user_without_wallets_asks_peer(self):
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'add', 'u': USER_3})
        self.assertEqual(self.last_sent()['message'], ADMIN_PEER_PROMPT)
        self.assertIn('⬅️ Назад', keyboard_labels(self.last_sent()['keyboard']))
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'abc'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'], ADMIN_PEER_BAD)
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '2000000009'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         admin_amount_prompt('[id333|Олег]', 2000000009, 'add'))
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '10'))
        self.assertEqual(self.storage.get_balance(2000000009, USER_3), 10)

    def test_open_games_list_and_cancel(self):
        self.storage.add_balance(CHAT_A, USER_2, 100)
        gid, m, _ = self.start_user_game(CHAT_A, USER_2, 50, 'heads')
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'games'})
        text = self.last_sent()['message']
        self.assertIn(f'#{gid}', text)
        self.assertIn('50 W-Coin на «Орёл»', text)
        self.assertEqual(keyboard_labels(self.last_sent()['keyboard']),
                         [f'❌ Отменить #{gid}', '⬅️ Назад'])
        payload = keyboard_payloads(self.last_sent()['keyboard'])[0]
        self.click(GROUP_ID, USER_1, payload)
        self.assertEqual(self.last_snack(), 'Игра отменена')
        self.assertEqual(self.storage.get_game(gid)['status'], 'cancelled')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 100)
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         admin_game_cancelled_text(gid, 50))
        chat_edits = [e for e in self.vk.edits if e['message_id'] == m]
        self.assertEqual(chat_edits[-1]['message'], game_cancelled_text(50))
        self.click(GROUP_ID, USER_1, payload)
        self.assertEqual(self.last_snack(), ADMIN_GAME_UNAVAILABLE)

    def test_open_games_empty(self):
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'games'})
        self.assertEqual(self.last_sent()['message'], ADMIN_GAMES_EMPTY)

    def test_chat_balance_command(self):
        self.storage.add_balance(CHAT_A, USER_2, 25)
        self.storage.add_earned(CHAT_A, USER_2, DAY, 3)
        self.send(CHAT_A, USER_1, '/баланс [id222|Мария]')
        sent = self.last_sent()
        self.assertEqual(sent['message'], admin_balance_text('[id222|Мария]', 25, 3))
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())
        before = len(self.vk.sent)
        self.send(CHAT_A, USER_2, '/баланс id111')
        self.assertEqual(len(self.vk.sent), before)
        self.send(CHAT_B, USER_1, '!баланс 222')
        self.assertEqual(self.last_sent()['message'],
                         admin_balance_text('[id222|Мария]', 0, 0))

    def test_admin_pending_expires(self):
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'user'})
        self.now = T0 + 301
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'id222'))
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)

    def test_find_user_by_screen_name(self):
        self.vk.screen_names = {'syt_nick': USER_2}
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'user'})
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, '@syt_nick'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         admin_user_card_text('[id222|Мария]', []))
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'user'})
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'https://vk.ru/syt_nick'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'],
                         admin_user_card_text('[id222|Мария]', []))
        self.click(GROUP_ID, USER_1, {'c': 'adm', 'a': 'user'})
        self.bot.handle_update(msg_update(GROUP_ID, USER_1, 'unknown_nick'))
        self.assertEqual(self.last_dm(GROUP_ID)['message'], ADMIN_USER_BAD)


OWNER = 444
CHAT_ADMIN = 556
DELEGATED = 667
MEMBER = 778


class ChatAdminPanelTests(BotTestBase):
    """Админ-панель беседы: владелец, назначенные админы, настройки и балансы."""

    def setUp(self):
        super().setUp()
        self.vk.roles[CHAT_A] = {OWNER: 'owner', CHAT_ADMIN: 'admin',
                                 DELEGATED: 'admin', MEMBER: 'member'}
        self.vk.names.update({OWNER: 'Владелец', CHAT_ADMIN: 'Админ',
                              DELEGATED: 'Назначенный', MEMBER: 'Участник'})
        self.send(CHAT_A, MEMBER, 'привет')  # бот узнаёт о беседе
        self.vk.sent.clear()
        self.vk.edits.clear()
        self.vk.event_answers.clear()
        self.vk.history.clear()

    def dm(self, user_id, text):
        self.bot.handle_update(msg_update(user_id, user_id, text))

    def dm_click(self, user_id, payload):
        self.bot.handle_update(cb_update(user_id, user_id, payload, event_id='ev', cmid=1))

    def test_owner_gets_panel_in_dm(self):
        self.dm(OWNER, 'админ')
        first = self.last_sent()
        self.assertEqual(first['peer_id'], OWNER)
        self.assertEqual(first['message'], CA_CHAT_LIST)
        root_labels = keyboard_labels(first['keyboard'])
        self.assertEqual(root_labels, [f'🏠 Беседа {CHAT_A}'])
        self.assertNotIn('⬅️ Назад', root_labels, 'на главном экране нет кнопки Назад')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'open', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_menu_text(CHAT_A, 50, True))
        labels = keyboard_labels(dm['keyboard'])
        self.assertIn('👑 Открыть админ-панель админу', labels)
        self.assertIn('⬅️ Назад', labels)
        self.assertIn({'c': 'ca', 'a': 'chance', 'p': CHAT_A},
                      keyboard_payloads(dm['keyboard']))
        self.assertEqual(len(self.vk.sent), 1, 'панель — одно редактируемое сообщение')

    def test_owner_sees_admin_button_under_replies(self):
        self.send(CHAT_A, OWNER, '/коин')
        sent = self.last_sent()
        self.assertIn('⚙️ Админ панель', keyboard_labels(sent['keyboard']))
        self.assertIn({'c': 'admopen', 'o': OWNER}, keyboard_payloads(sent['keyboard']))
        # под ответом на /топ коин (сообщение без обычной клавиатуры) тоже есть кнопка
        self.storage.add_balance(CHAT_A, OWNER, 10)
        self.send(CHAT_A, OWNER, '/топ коин')
        self.assertIn('⚙️ Админ панель', keyboard_labels(self.last_sent()['keyboard']))

    def test_no_admin_button_when_stakes_keyboard_is_full(self):
        # ВК-лимит — 10 кнопок: на первой странице ставок их уже 10, 11-я не добавляется.
        self.storage.add_balance(CHAT_A, OWNER, 100)
        self.send(CHAT_A, OWNER, '/коин')
        m = self.last_sent()['id']
        self.click(CHAT_A, OWNER, {'c': 'play', 'k': 'bot'}, cmid=m)
        edit = self.last_edit()
        self.assertEqual(edit['message'], bet_prompt(100, 'bot'))
        labels = keyboard_labels(edit['keyboard'])
        self.assertEqual(len(labels), 10)
        self.assertIn('✏️ Своя ставка', labels)
        self.assertNotIn('⚙️ Админ панель', labels)
        # на второй странице кнопок меньше — «Админ панель» помещается
        self.click(CHAT_A, OWNER, {'c': 'stakes', 'k': 'bot', 'p': 1}, cmid=m)
        labels1 = keyboard_labels(self.last_edit()['keyboard'])
        self.assertIn('⚙️ Админ панель', labels1)
        self.assertLessEqual(len(labels1), 10)

    def test_member_and_undelegated_admin_have_no_access(self):
        self.send(CHAT_A, MEMBER, '/коин')
        self.assertNotIn('⚙️ Админ панель', keyboard_labels(self.last_sent()['keyboard']))
        self.vk.sent.clear()
        self.send(CHAT_A, CHAT_ADMIN, '/коин')
        self.assertNotIn('⚙️ Админ панель', keyboard_labels(self.last_sent()['keyboard']))
        self.vk.sent.clear()
        self.dm(CHAT_ADMIN, 'админ')
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)
        self.click(CHAT_A, CHAT_ADMIN, {'c': 'admopen', 'o': CHAT_ADMIN})
        self.assertEqual(self.last_snack(), ADMIN_NO_ACCESS)

    def test_chat_button_opens_panel_in_dm(self):
        self.send(CHAT_A, OWNER, '/коин')
        self.click(CHAT_A, OWNER, {'c': 'admopen', 'o': OWNER})
        self.assertEqual(self.last_snack(), CA_OPENED_SNACK)
        dm = self.last_sent()
        self.assertEqual(dm['peer_id'], OWNER)
        self.assertEqual(dm['message'], CA_CHAT_LIST)
        self.assertEqual(keyboard_labels(dm['keyboard']), [f'🏠 Беседа {CHAT_A}'])

    def test_chat_button_foreign_and_outdated(self):
        self.click(CHAT_A, MEMBER, {'c': 'admopen', 'o': OWNER})
        self.assertEqual(self.last_snack(), BTN_NOT_YOURS)
        self.click(CHAT_A, OWNER, {'c': 'admopen'})
        self.assertEqual(self.last_snack(), BTN_OUTDATED)

    def test_chat_button_falls_back_to_dm_hint(self):
        self.vk.fail_send_to.add(OWNER)  # ВК не даёт сообществу написать первым
        self.click(CHAT_A, OWNER, {'c': 'admopen', 'o': OWNER})
        self.assertEqual(self.last_snack(), CA_DM_HINT_SNACK)

    def test_every_submenu_has_back_button(self):
        self.dm(OWNER, 'админ')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_chance_prompt(50))
        self.assertEqual(keyboard_payloads(dm['keyboard'])[0],
                         {'c': 'ca', 'a': 'open', 'p': CHAT_A})
        self.assertEqual(keyboard_labels(dm['keyboard']), ['⬅️ Назад'])
        self.dm(OWNER, '200')
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], CA_CHANCE_BAD + '\n\n' + ca_chance_prompt(50))
        self.assertEqual(keyboard_labels(dm['keyboard']), ['⬅️ Назад'])
        self.dm(OWNER, '50')
        self.storage.add_balance(CHAT_A, USER_1, 10)
        self.dm_click(OWNER, {'c': 'ca', 'a': 'bal', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_balance_menu(CHAT_A))
        self.assertEqual(keyboard_labels(dm['keyboard']), ['➕ Выдать', '➖ Списать', '⬅️ Назад'])
        self.dm_click(OWNER, {'c': 'ca', 'a': 'baladd', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], CA_USER_PROMPT)
        self.assertEqual(keyboard_labels(dm['keyboard']), ['⬅️ Назад'])
        self.dm(OWNER, 'id111')
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_amount_prompt('[id111|Иван]', CHAT_A, 'add'))
        self.assertEqual(keyboard_labels(dm['keyboard']), ['⬅️ Назад'])
        self.dm_click(OWNER, {'c': 'ca', 'a': 'admins', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_admins_text(CHAT_A))
        self.assertEqual(keyboard_labels(dm['keyboard'])[-1], '⬅️ Назад')
        self.assertEqual(len(self.vk.sent), 1, 'вся навигация — правка одного сообщения')

    def test_chance_change_allows_boundaries(self):
        self.storage.add_chat_admin(CHAT_A, DELEGATED, OWNER, T0)
        self.dm(OWNER, 'админ')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(OWNER, '75')
        self.assertEqual(self.storage.get_chat_settings(CHAT_A), (75, True))
        self.assertEqual(self.last_dm(OWNER)['message'], ca_menu_text(CHAT_A, 75, True))
        note = ca_chance_notice('[id444|Владелец]', CHAT_A, 75)
        self.assertEqual([m['peer_id'] for m in self.vk.sent if m['message'] == note],
                         [DELEGATED], 'уведомление — другим админам, автор видит панель')
        # 100/0 разрешены
        self.dm_click(OWNER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(OWNER, '100')
        self.assertEqual(self.storage.get_chat_settings(CHAT_A)[0], 100)
        self.dm_click(OWNER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(OWNER, '0')
        self.assertEqual(self.storage.get_chat_settings(CHAT_A)[0], 0)
        # нечисловое и вне диапазона — ошибка, настройка не меняется
        self.dm_click(OWNER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(OWNER, 'много')
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], CA_CHANCE_BAD + '\n\n' + ca_chance_prompt(0))
        self.assertEqual(keyboard_labels(dm['keyboard']), ['⬅️ Назад'])
        self.dm(OWNER, '101')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         CA_CHANCE_BAD + '\n\n' + ca_chance_prompt(0))
        self.assertEqual(self.storage.get_chat_settings(CHAT_A)[0], 0)

    def test_chance_applied_in_bot_game(self):
        self.storage.add_balance(CHAT_A, MEMBER, 10)
        self.storage.set_heads_chance(CHAT_A, 100, OWNER, T0)
        m = self.open_profile(CHAT_A, MEMBER)
        self.click(CHAT_A, MEMBER, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, MEMBER, {'c': 'stake', 'k': 'bot', 'a': 1}, cmid=m)
        self.rng.values = [0.9]  # при 50% это решка, при 100% орла — всё равно орёл
        self.click(CHAT_A, MEMBER, {'c': 'side', 'k': 'bot', 'a': 1, 's': 'heads'}, cmid=m)
        self.assertEqual(self.last_snack(), '🏆 Ты выиграл +1 W-Coin')
        self.assertEqual(self.storage.get_balance(CHAT_A, MEMBER), 11)

    def test_edge_toggle_changes_user_game(self):
        self.storage.add_chat_admin(CHAT_A, DELEGATED, OWNER, T0)
        self.dm(OWNER, 'админ')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'edge', 'p': CHAT_A})
        self.assertEqual(self.storage.get_chat_settings(CHAT_A), (50, False))
        self.assertEqual(self.last_snack(), '🪙 Ребро: отключено')
        self.assertEqual(self.last_dm(OWNER)['message'], ca_menu_text(CHAT_A, 50, False))
        self.assertTrue(any(m['peer_id'] == DELEGATED and
                            m['message'] == ca_edge_notice('[id444|Владелец]', CHAT_A, False)
                            for m in self.vk.sent))
        self.assertFalse(any(m['peer_id'] == OWNER and
                             m['message'] == ca_edge_notice('[id444|Владелец]', CHAT_A, False)
                             for m in self.vk.sent))
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 100)
        gid, gm, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.rng.values = [0.005]  # ребро отключено: решает сторона, 0.005 < 0.5 → орёл
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=gm)
        self.assertEqual(self.storage.get_game(gid)['result'], 'heads')
        # включаем обратно — «ребро» снова возможно
        self.dm_click(OWNER, {'c': 'ca', 'a': 'edge', 'p': CHAT_A})
        self.assertEqual(self.storage.get_chat_settings(CHAT_A), (50, True))
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 100)
        gid2, gm2, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.rng.values = [0.005]
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid2}, cmid=gm2)
        self.assertEqual(self.storage.get_game(gid2)['result'], 'edge')

    def test_balance_add_and_sub(self):
        self.storage.add_chat_admin(CHAT_A, DELEGATED, OWNER, T0)
        self.dm(OWNER, 'админ')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'bal', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_balance_menu(CHAT_A))
        self.assertEqual(keyboard_labels(dm['keyboard']), ['➕ Выдать', '➖ Списать', '⬅️ Назад'])
        self.dm_click(OWNER, {'c': 'ca', 'a': 'baladd', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], CA_USER_PROMPT)
        self.assertEqual(keyboard_labels(dm['keyboard']), ['⬅️ Назад'])
        self.dm(OWNER, 'не пойми что')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         CA_USER_BAD + '\n\n' + CA_USER_PROMPT)
        self.dm(OWNER, 'https://vk.com/id111')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         ca_amount_prompt('[id111|Иван]', CHAT_A, 'add'))
        self.dm(OWNER, 'пятьдесят')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         CA_AMOUNT_BAD + '\n\n' + ca_amount_prompt('[id111|Иван]', CHAT_A, 'add'))
        self.dm(OWNER, '50')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_balance_done('[id111|Иван]', CHAT_A, 50, 50))
        self.assertEqual(keyboard_labels(dm['keyboard']), ['➕ Выдать', '➖ Списать', '⬅️ Назад'])
        self.assertTrue(any(
            m['peer_id'] == DELEGATED and m['message'] == ca_balance_notice(
                '[id444|Владелец]', '[id111|Иван]', CHAT_A, 50, 50) for m in self.vk.sent))
        self.assertFalse(any(
            m['peer_id'] == OWNER and m['message'] == ca_balance_notice(
                '[id444|Владелец]', '[id111|Иван]', CHAT_A, 50, 50) for m in self.vk.sent))
        # списание
        self.dm_click(OWNER, {'c': 'ca', 'a': 'balsub', 'p': CHAT_A})
        self.assertEqual(self.last_dm(OWNER)['message'], CA_USER_PROMPT)
        self.dm(OWNER, 'id111')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         ca_amount_prompt('[id111|Иван]', CHAT_A, 'sub'))
        self.dm(OWNER, '70')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         CA_SUB_INSUFFICIENT + '\n\n' + ca_amount_prompt(
                             '[id111|Иван]', CHAT_A, 'sub'))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        self.dm(OWNER, '20')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 30)
        self.assertEqual(self.last_dm(OWNER)['message'],
                         ca_balance_done('[id111|Иван]', CHAT_A, -20, 30))
        self.assertEqual(len([m for m in self.vk.sent if m['peer_id'] == OWNER]), 1,
                         'владельцу не шлётся спам — только одна панель')

    def test_owner_delegates_access_to_chat_admin(self):
        self.dm(CHAT_ADMIN, 'админ')
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)
        self.dm(OWNER, 'админ')
        self.assertEqual(self.last_sent()['message'], CA_CHAT_LIST)
        self.dm_click(OWNER, {'c': 'ca', 'a': 'open', 'p': CHAT_A})
        self.dm_click(OWNER, {'c': 'ca', 'a': 'admins', 'p': CHAT_A})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_admins_text(CHAT_A))
        labels = keyboard_labels(dm['keyboard'])
        self.assertIn('⬜ Админ', labels)
        self.assertIn('⬜ Назначенный', labels)
        self.assertNotIn('⬜ Владелец', labels)
        self.assertIn('⬅️ Назад', labels)
        payload = {'c': 'ca', 'a': 'toggleadm', 'p': CHAT_A, 'u': CHAT_ADMIN, 'pg': 0}
        self.dm_click(OWNER, payload)
        self.assertEqual(self.last_snack(), '✅ Готово')
        self.assertTrue(self.storage.is_chat_admin(CHAT_A, CHAT_ADMIN))
        self.assertTrue(any(
            m['peer_id'] == CHAT_ADMIN
            and m['message'] == ca_delegate_notice('[id444|Владелец]', CHAT_A)
            for m in self.vk.sent))
        self.assertIn('✅ Админ', keyboard_labels(self.last_dm(OWNER)['keyboard']))
        self.assertEqual(len([m for m in self.vk.sent if m['peer_id'] == OWNER]), 1)
        # новый админ видит кнопку в чате и открывает панель в ЛС, но без кнопки делегирования
        self.send(CHAT_A, CHAT_ADMIN, '/коин')
        self.assertIn('⚙️ Админ панель', keyboard_labels(self.last_sent()['keyboard']))
        self.dm(CHAT_ADMIN, 'админ')
        self.assertEqual(self.last_sent()['peer_id'], CHAT_ADMIN)
        self.assertEqual(self.last_sent()['message'], CA_CHAT_LIST)
        self.dm_click(CHAT_ADMIN, {'c': 'ca', 'a': 'open', 'p': CHAT_A})
        dm = self.last_dm(CHAT_ADMIN)
        self.assertEqual(dm['message'], ca_menu_text(CHAT_A, 50, True))
        admin_labels = keyboard_labels(dm['keyboard'])
        self.assertNotIn('👑 Открыть админ-панель админу', admin_labels)
        self.assertIn('💰 Баланс', admin_labels)
        # делегировать дальше нельзя
        self.dm_click(CHAT_ADMIN, {'c': 'ca', 'a': 'admins', 'p': CHAT_A})
        self.assertEqual(self.last_dm(CHAT_ADMIN)['message'], CA_OWNER_ONLY)
        # владелец отзывает доступ
        self.dm_click(OWNER, {'c': 'ca', 'a': 'admins', 'p': CHAT_A})
        self.dm_click(OWNER, payload)
        self.assertFalse(self.storage.is_chat_admin(CHAT_A, CHAT_ADMIN))
        self.assertIn('⬜ Админ', keyboard_labels(self.last_dm(OWNER)['keyboard']))

    def test_delegated_admin_needs_chat_admin_rights(self):
        self.storage.add_chat_admin(CHAT_A, MEMBER, OWNER, T0)  # не админ в ВК
        self.dm(MEMBER, 'админ')
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)
        self.storage.add_chat_admin(CHAT_A, CHAT_ADMIN, OWNER, T0)
        self.vk.roles[CHAT_A][CHAT_ADMIN] = 'member'  # разжалован в ВК
        self.dm(CHAT_ADMIN, 'админ')
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)

    def test_admins_list_pagination(self):
        for i in range(8):
            self.vk.roles[CHAT_A][900 + i] = 'admin'
            self.vk.names[900 + i] = f'Админ{i}'
        self.dm(OWNER, 'админ')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'admins', 'p': CHAT_A})
        labels = keyboard_labels(self.last_dm(OWNER)['keyboard'])
        self.assertEqual(sum(1 for x in labels if x.startswith(('✅ ', '⬜ '))), 6)
        self.assertIn('След. ▶️', labels)
        self.assertIn('⬅️ Назад', labels)
        self.dm_click(OWNER, {'c': 'ca', 'a': 'admins', 'p': CHAT_A, 'pg': 1})
        labels2 = keyboard_labels(self.last_dm(OWNER)['keyboard'])
        self.assertEqual(sum(1 for x in labels2 if x.startswith(('✅ ', '⬜ '))), 4)
        self.assertIn('◀️ Пред.', labels2)
        self.assertEqual(len(self.vk.sent), 1, 'листание страниц правит то же сообщение')

    def test_multiple_chats_list_and_selection(self):
        self.vk.roles[CHAT_B] = {OWNER: 'owner'}
        self.send(CHAT_B, OWNER, 'привет')
        self.vk.sent.clear()
        self.vk.history.clear()
        self.dm(OWNER, 'админ')
        first = self.last_sent()
        self.assertEqual(first['message'], CA_CHAT_LIST)
        labels = keyboard_labels(first['keyboard'])
        self.assertIn(f'🏠 Беседа {CHAT_A}', labels)
        self.assertIn(f'🏠 Беседа {CHAT_B}', labels)
        self.assertNotIn('⬅️ Назад', labels, 'главный экран — без Назад')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'open', 'p': CHAT_B})
        dm = self.last_dm(OWNER)
        self.assertEqual(dm['message'], ca_menu_text(CHAT_B, 50, True))
        self.assertIn('⬅️ Назад', keyboard_labels(dm['keyboard']))
        self.assertNotIn('🔁 Сменить беседу', keyboard_labels(dm['keyboard']))
        self.assertEqual(keyboard_payloads(dm['keyboard'])[-1], {'c': 'ca', 'a': 'home'})
        self.dm_click(OWNER, {'c': 'ca', 'a': 'home'})
        self.assertEqual(self.last_dm(OWNER)['message'], CA_CHAT_LIST)
        self.assertEqual(len(self.vk.sent), 1, 'панель — одно редактируемое сообщение')

    def test_delegated_admin_change_notifies_other_delegated(self):
        self.storage.add_chat_admin(CHAT_A, CHAT_ADMIN, OWNER, T0)
        self.storage.add_chat_admin(CHAT_A, DELEGATED, OWNER, T0)
        self.dm(CHAT_ADMIN, 'админ')
        self.assertEqual(self.last_sent()['message'], CA_CHAT_LIST)
        self.dm_click(CHAT_ADMIN, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(CHAT_ADMIN, '40')
        self.assertEqual(self.storage.get_chat_settings(CHAT_A), (40, True))
        self.assertEqual(self.last_dm(CHAT_ADMIN)['message'],
                         ca_menu_text(CHAT_A, 40, True))
        note = ca_chance_notice('[id556|Админ]', CHAT_A, 40)
        peers = sorted(m['peer_id'] for m in self.vk.sent if m['message'] == note)
        self.assertEqual(peers, [DELEGATED])
        self.assertNotIn(OWNER, peers)
        self.assertNotIn(CHAT_ADMIN, peers)

    def test_panel_denied_without_rights_after_reset(self):
        self.dm(CHAT_ADMIN, 'админ')
        self.assertEqual(self.last_sent()['message'], WELCOME_HINT)
        self.dm_click(CHAT_ADMIN, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.assertEqual(self.last_snack(), ADMIN_NO_ACCESS)
        self.assertTrue(any(m['message'] == CA_NO_ACCESS for m in self.vk.sent))

    def test_super_admin_sees_new_panel(self):
        self.bot.config = Config(token='test-token', group_id=GROUP_ID,
                                 data_dir=Path(self._tmp.name), db_path=self.db_path,
                                 admin_ids=(MEMBER,))
        self.send(CHAT_A, MEMBER, '/коин')
        self.assertIn('⚙️ Админ панель', keyboard_labels(self.last_sent()['keyboard']))
        self.vk.sent.clear()
        self.vk.history.clear()
        self.dm(MEMBER, 'админ')
        first = self.last_sent()
        self.assertEqual(first['message'], CA_CHAT_LIST)
        labels = keyboard_labels(first['keyboard'])
        self.assertIn(f'🏠 Беседа {CHAT_A}', labels)
        self.assertIn('🛠 Общая админ-панель', labels)
        self.assertNotIn('⬅️ Назад', labels)
        self.dm_click(MEMBER, {'c': 'ca', 'a': 'open', 'p': CHAT_A})
        dm = self.last_dm(MEMBER)
        self.assertEqual(dm['message'], ca_menu_text(CHAT_A, 50, True))
        self.assertIn('🛠 Общая админ-панель', keyboard_labels(dm['keyboard']))
        self.assertIn('⬅️ Назад', keyboard_labels(dm['keyboard']))
        self.assertNotIn('👑 Открыть админ-панель админу', keyboard_labels(dm['keyboard']))
        self.dm_click(MEMBER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(MEMBER, '30')
        self.assertEqual(self.storage.get_chat_settings(CHAT_A), (30, True))
        self.assertEqual(self.last_dm(MEMBER)['message'], ca_menu_text(CHAT_A, 30, True))
        # из новой панели открывается общая админ-панель — в том же сообщении
        self.dm_click(MEMBER, {'c': 'adm', 'a': 'menu'})
        self.assertEqual(self.last_dm(MEMBER)['message'], ADMIN_MENU_TEXT)
        self.click(CHAT_A, MEMBER, {'c': 'admopen', 'o': MEMBER})
        self.assertEqual(self.last_snack(), CA_OPENED_SNACK)
        self.assertEqual(self.last_sent()['message'], CA_CHAT_LIST)

    def test_new_panel_accepts_screen_name(self):
        self.vk.screen_names = {'syt_nick': USER_1}
        self.dm(OWNER, 'админ')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'baladd', 'p': CHAT_A})
        self.dm(OWNER, 'vk.ru/syt_nick')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         ca_amount_prompt('[id111|Иван]', CHAT_A, 'add'))
        self.dm(OWNER, '10')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 10)
        self.dm_click(OWNER, {'c': 'ca', 'a': 'balsub', 'p': CHAT_A})
        self.dm(OWNER, '@syt_nick')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         ca_amount_prompt('[id111|Иван]', CHAT_A, 'sub'))
        self.dm(OWNER, '3')
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 7)
        self.dm_click(OWNER, {'c': 'ca', 'a': 'baladd', 'p': CHAT_A})
        self.dm(OWNER, 'not_a_nick')
        self.assertEqual(self.last_dm(OWNER)['message'],
                         CA_USER_BAD + '\n\n' + CA_USER_PROMPT)

    def test_panel_edits_single_message_no_spam(self):
        self.dm(OWNER, 'админ')
        self.assertEqual(len(self.vk.sent), 1)
        panel_id = self.vk.sent[0]['id']
        self.dm_click(OWNER, {'c': 'ca', 'a': 'open', 'p': CHAT_A})
        self.dm_click(OWNER, {'c': 'ca', 'a': 'chance', 'p': CHAT_A})
        self.dm(OWNER, '60')
        self.dm_click(OWNER, {'c': 'ca', 'a': 'edge', 'p': CHAT_A})
        self.dm_click(OWNER, {'c': 'ca', 'a': 'home'})
        self.assertEqual(len(self.vk.sent), 1, 'панель не плодит сообщения')
        self.assertTrue(all(e['message_id'] == panel_id for e in self.vk.edits))
        self.assertEqual(self.last_dm(OWNER)['message'], CA_CHAT_LIST)
        self.assertEqual(self.storage.get_chat_settings(CHAT_A), (60, False))


class TopupCommandTests(BotTestBase):
    """Команда !пополнить N реплаем на сообщение игрока — для админов беседы."""

    def setUp(self):
        super().setUp()
        self.vk.roles[CHAT_A] = {OWNER: 'owner', CHAT_ADMIN: 'admin', DELEGATED: 'admin',
                                 MEMBER: 'member', USER_1: 'member', USER_2: 'member'}
        self.vk.names.update({OWNER: 'Владелец', CHAT_ADMIN: 'Админ',
                              DELEGATED: 'Назначенный', MEMBER: 'Участник'})
        self.send(CHAT_A, MEMBER, 'привет')
        self.vk.sent.clear()
        self.vk.edits.clear()
        self.vk.event_answers.clear()
        self.vk.history.clear()

    def test_owner_tops_up_by_reply(self):
        self.send(CHAT_A, OWNER, '!пополнить 50', reply_from=USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 50)
        sent = self.last_sent()
        self.assertEqual(sent['message'], topup_done_text(
            '[id444|Владелец]', '[id111|Иван]', 50, 50))
        self.assertIn('⚙️ Админ панель', keyboard_labels(sent['keyboard']))
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())

    def test_delegated_admin_tops_up(self):
        self.storage.add_chat_admin(CHAT_A, CHAT_ADMIN, OWNER, T0)
        self.send(CHAT_A, CHAT_ADMIN, '/пополнить 25', reply_from=USER_2)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 25)

    def test_non_admin_cannot_top_up(self):
        self.send(CHAT_A, MEMBER, '!пополнить 50', reply_from=USER_1)
        self.send(CHAT_A, CHAT_ADMIN, '!пополнить 50', reply_from=USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)
        self.assertEqual(self.vk.sent, [])

    def test_topup_without_reply(self):
        self.send(CHAT_A, OWNER, '!пополнить 50')
        self.assertEqual(self.last_sent()['message'], TOPUP_NO_REPLY)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)

    def test_topup_reply_to_bot_message(self):
        self.send(CHAT_A, OWNER, '!пополнить 50', reply_from=-GROUP_ID)
        self.assertEqual(self.last_sent()['message'], TOPUP_BAD_TARGET)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)


class WriteoffCommandTests(BotTestBase):
    """Команда !списать N реплаем на сообщение игрока — для админов беседы."""

    def setUp(self):
        super().setUp()
        self.vk.roles[CHAT_A] = {OWNER: 'owner', CHAT_ADMIN: 'admin', DELEGATED: 'admin',
                                 MEMBER: 'member', USER_1: 'member', USER_2: 'member'}
        self.vk.names.update({OWNER: 'Владелец', CHAT_ADMIN: 'Админ',
                              DELEGATED: 'Назначенный', MEMBER: 'Участник'})
        self.send(CHAT_A, MEMBER, 'привет')
        self.vk.sent.clear()
        self.vk.edits.clear()
        self.vk.event_answers.clear()
        self.vk.history.clear()

    def test_owner_writes_off_by_reply(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, OWNER, '!списать 40', reply_from=USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 60)
        sent = self.last_sent()
        self.assertEqual(sent['message'], writeoff_done_text(
            '[id444|Владелец]', '[id111|Иван]', 40, 60))
        self.assertIn('⚙️ Админ панель', keyboard_labels(sent['keyboard']))
        self.assertIn((CHAT_A, sent['id'], T0 + 60), self.storage.pending_deletions())

    def test_delegated_admin_writes_off(self):
        self.storage.add_chat_admin(CHAT_A, CHAT_ADMIN, OWNER, T0)
        self.storage.add_balance(CHAT_A, USER_2, 50)
        self.send(CHAT_A, CHAT_ADMIN, '/списать 20', reply_from=USER_2)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_2), 30)

    def test_writeoff_full_balance_to_zero(self):
        self.storage.add_balance(CHAT_A, USER_1, 10)
        self.send(CHAT_A, OWNER, '!списать 10', reply_from=USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 0)
        self.assertEqual(self.last_sent()['message'], writeoff_done_text(
            '[id444|Владелец]', '[id111|Иван]', 10, 0))

    def test_writeoff_insufficient_leaves_balance(self):
        self.storage.add_balance(CHAT_A, USER_1, 10)
        self.send(CHAT_A, OWNER, '!списать 50', reply_from=USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 10)
        self.assertEqual(self.last_sent()['message'],
                         writeoff_insufficient_text('[id111|Иван]', 10))

    def test_non_admin_cannot_write_off(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, MEMBER, '!списать 50', reply_from=USER_1)
        self.send(CHAT_A, CHAT_ADMIN, '!списать 50', reply_from=USER_1)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)
        self.assertEqual(self.vk.sent, [])

    def test_writeoff_without_reply(self):
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.send(CHAT_A, OWNER, '!списать 50')
        self.assertEqual(self.last_sent()['message'], WRITEOFF_NO_REPLY)
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 100)

    def test_writeoff_reply_to_bot_message(self):
        self.send(CHAT_A, OWNER, '!списать 50', reply_from=-GROUP_ID)
        self.assertEqual(self.last_sent()['message'], WRITEOFF_BAD_TARGET)


class AgainButtonTests(BotTestBase):
    """Кнопка «Сыграть ещё раз»: удалить результат и вернуть к выбору игры."""

    def setUp(self):
        super().setUp()
        self.storage.add_balance(CHAT_A, USER_1, 100)
        self.storage.add_balance(CHAT_A, USER_2, 100)

    def finish_bot_game(self, stake=10, side='heads', rng_values=(0.1,)):
        m = self.open_profile(CHAT_A, USER_1)
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=m)
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': stake}, cmid=m)
        self.rng.values = list(rng_values)
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': stake, 's': side}, cmid=m)
        return m

    def test_bot_game_again_deletes_message_and_returns_to_game_choice(self):
        m = self.finish_bot_game()
        self.assertEqual(self.last_snack(), '🏆 Ты выиграл +10 W-Coin')
        result_edit = self.last_edit()
        self.assertEqual(result_edit['message_id'], m)
        again_btn = json.loads(result_edit['keyboard'])['buttons'][0][0]
        self.assertEqual(again_btn['color'], 'positive')
        sent_before = len(self.vk.sent)
        self.click(CHAT_A, USER_1, {'c': 'again', 'k': 'bot', 'o': USER_1}, cmid=m)
        self.assertEqual(self.last_snack(), '🎮 Выберите игру')
        self.assertIn((CHAT_A, m), self.vk.deleted)
        self.assertEqual(len(self.vk.sent), sent_before + 1, 'бот прислал новое сообщение')
        new_msg = self.last_sent()
        self.assertEqual(new_msg['message'], profile_text('[id111|Иван]', 110, 10))
        self.assertEqual(keyboard_labels(new_msg['keyboard']),
                         ['🎮 Сыграть с пользователем', '🤖 Сыграть с ботом',
                          '💸 Отправить баланс пользователю'])
        self.assertEqual(keyboard_payloads(new_msg['keyboard'])[:2],
                         [{'c': 'play', 'k': 'user', 'o': USER_1},
                          {'c': 'play', 'k': 'bot', 'o': USER_1}])
        self.assertEqual(self.storage.get_flow_message(CHAT_A, USER_1), new_msg['id'])
        self.assertEqual([d for d in self.storage.pending_deletions() if d[1] == m], [],
                         'старое сообщение убрано из очереди автоудаления')
        self.assertIn((CHAT_A, new_msg['id'], T0 + 60), self.storage.pending_deletions())
        # игра продолжается в новом сообщении: выбор «Сыграть с ботом» → ставка → сторона
        new_id = new_msg['id']
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'bot'}, cmid=new_id)
        self.assertEqual(self.last_edit()['message_id'], new_id)
        self.assertEqual(self.last_edit()['message'], bet_prompt(110, 'bot'))
        self.click(CHAT_A, USER_1, {'c': 'stake', 'k': 'bot', 'a': 5}, cmid=new_id)
        self.assertEqual(self.last_edit()['message_id'], new_id)
        self.rng.values = [0.9]  # решка
        self.click(CHAT_A, USER_1, {'c': 'side', 'k': 'bot', 'a': 5, 's': 'tails'}, cmid=new_id)
        self.assertEqual(self.last_snack(), '🏆 Ты выиграл +5 W-Coin')
        self.assertEqual(self.last_edit()['message_id'], new_id)
        self.assertIn('🔄 Сыграть ещё раз', keyboard_labels(self.last_edit()['keyboard']))
        self.assertEqual(self.storage.get_balance(CHAT_A, USER_1), 115)

    def test_again_foreign_and_outdated(self):
        m = self.finish_bot_game()
        self.click(CHAT_A, USER_2, {'c': 'again', 'k': 'bot', 'o': USER_1}, cmid=m)
        self.assertEqual(self.last_snack(), BTN_NOT_YOURS)
        self.assertEqual(self.vk.deleted, [])
        self.click(CHAT_A, USER_1, {'c': 'again', 'k': 'bot'}, cmid=m)
        self.assertEqual(self.last_snack(), BTN_OUTDATED)
        self.assertEqual(self.vk.deleted, [])
        self.click(CHAT_A, USER_1, {'c': 'again', 'k': 'other', 'o': USER_1}, cmid=m)
        self.assertIsNone(self.last_snack())
        self.assertEqual(self.vk.deleted, [])

    def test_user_game_again_for_creator(self):
        gid, gm, _ = self.start_user_game(CHAT_A, USER_1, 50, 'heads')
        self.rng.values = [0.5, 0.1]  # орёл
        self.click(CHAT_A, USER_2, {'c': 'join', 'g': gid}, cmid=gm)
        edit = self.last_edit()
        self.assertEqual(edit['message_id'], gm)
        self.assertEqual(keyboard_labels(edit['keyboard']), ['🔄 Сыграть ещё раз'])
        self.assertEqual(keyboard_payloads(edit['keyboard']),
                         [{'c': 'again', 'k': 'user', 'o': USER_1}])
        # соперник нажать не может
        self.click(CHAT_A, USER_2, {'c': 'again', 'k': 'user', 'o': USER_1}, cmid=gm)
        self.assertEqual(self.last_snack(), BTN_NOT_YOURS)
        self.assertEqual(self.vk.deleted, [])
        # создатель нажимает: сообщение игры удаляется, приходит меню выбора игры
        sent_before = len(self.vk.sent)
        self.click(CHAT_A, USER_1, {'c': 'again', 'k': 'user', 'o': USER_1}, cmid=gm)
        self.assertEqual(self.last_snack(), '🎮 Выберите игру')
        self.assertIn((CHAT_A, gm), self.vk.deleted)
        self.assertEqual(len(self.vk.sent), sent_before + 1)
        new_msg = self.last_sent()
        self.assertEqual(new_msg['message'], profile_text('[id111|Иван]', 150, 50))
        self.assertEqual(keyboard_labels(new_msg['keyboard']),
                         ['🎮 Сыграть с пользователем', '🤖 Сыграть с ботом',
                          '💸 Отправить баланс пользователю'])
        self.assertEqual(keyboard_payloads(new_msg['keyboard'])[:2],
                         [{'c': 'play', 'k': 'user', 'o': USER_1},
                          {'c': 'play', 'k': 'bot', 'o': USER_1}])
        self.assertEqual(self.storage.get_flow_message(CHAT_A, USER_1), new_msg['id'])
        # выбор «Сыграть с пользователем» ведёт к выбору ставки в этом же сообщении
        new_id = new_msg['id']
        self.click(CHAT_A, USER_1, {'c': 'play', 'k': 'user'}, cmid=new_id)
        self.assertEqual(self.last_edit()['message_id'], new_id)
        self.assertEqual(self.last_edit()['message'], bet_prompt(150, 'user'))
        self.assertEqual(keyboard_payloads(self.last_edit()['keyboard'])[0],
                         {'c': 'stake', 'k': 'user', 'a': 1, 'o': USER_1})


class KeyboardColorTests(unittest.TestCase):
    def test_callback_buttons_have_colors(self):
        from keyboards import (
            admin_back_keyboard, admin_chats_keyboard, admin_games_keyboard,
            admin_menu_keyboard, admin_panel_button, admin_user_keyboard, again_keyboard,
            ca_admins_keyboard, ca_back_keyboard, ca_balance_keyboard,
            ca_chat_list_keyboard, ca_menu_keyboard, custom_stake_keyboard,
            join_keyboard, members_keyboard, profile_keyboard, sides_keyboard,
            stakes_keyboard, transfer_methods_keyboard,
        )
        flat = lambda kb: [b for row in kb['buttons'] for b in row]  # noqa: E731
        self.assertEqual([b['color'] for b in flat(profile_keyboard(USER_1))],
                         ['primary', 'positive', 'secondary'])
        self.assertEqual(again_keyboard('bot', USER_1)['buttons'][0][0]['color'], 'positive')
        self.assertEqual([b['color'] for b in flat(sides_keyboard('bot', 50, USER_1))],
                         ['positive', 'negative'])
        self.assertEqual(join_keyboard(1)['buttons'][0][0]['color'], 'positive')
        self.assertEqual([b['color'] for b in flat(ca_balance_keyboard(CHAT_A))],
                         ['positive', 'negative', 'secondary'])
        self.assertEqual([b['color'] for b in flat(admin_user_keyboard(USER_1))],
                         ['positive', 'negative', 'secondary'])
        self.assertEqual(admin_panel_button(USER_1)['color'], 'primary')
        self.assertEqual(ca_back_keyboard('open', CHAT_A)['buttons'][0][0]['color'],
                         'secondary')
        self.assertEqual(admin_back_keyboard()['buttons'][0][0]['color'], 'secondary')
        self.assertEqual(custom_stake_keyboard('bot', USER_1)['buttons'][0][0]['color'],
                         'secondary')
        # Кнопки ставок разноцветные (чередуются все 4 доступных цвета ВК)
        kb0 = stakes_keyboard('bot', 0, USER_1)
        colors0 = [b['color'] for b in flat(kb0)]
        self.assertEqual(colors0[:8], ['primary', 'positive', 'negative', 'secondary',
                                       'primary', 'positive', 'negative', 'secondary'])
        self.assertEqual(set(colors0), {'primary', 'positive', 'negative', 'secondary'})
        self.assertEqual(kb0['buttons'][2][0]['action']['label'], '✏️ Своя ставка')
        self.assertEqual(kb0['buttons'][2][0]['color'], 'positive')
        kb1 = stakes_keyboard('bot', 1, USER_1)
        self.assertEqual(set(b['color'] for b in flat(kb1)),
                         {'primary', 'positive', 'negative', 'secondary'})
        # Цвет задан у каждой callback-кнопки и входит в допустимые ВК значения
        valid = {'primary', 'positive', 'negative', 'secondary'}
        keyboards = [
            stakes_keyboard('bot', 0, USER_1), stakes_keyboard('bot', 1, USER_1),
            custom_stake_keyboard('bot', USER_1),
            transfer_methods_keyboard(USER_1), members_keyboard([(USER_1, 'Иван')], USER_1),
            ca_menu_keyboard(CHAT_A, True, True),
            ca_chat_list_keyboard([(CHAT_A, 'owner')], 0, 2, True),
            ca_admins_keyboard(CHAT_A, [(USER_1, 'Иван', True), (USER_2, 'Мария', False)]),
            admin_menu_keyboard(), admin_chats_keyboard(USER_1, 'add', [(CHAT_A, 10)]),
            admin_games_keyboard([{'id': 1}]),
        ]
        for kb in keyboards:
            for btn in flat(kb):
                self.assertEqual(btn['action']['type'], 'callback')
                self.assertIn(btn.get('color'), valid)


class ConfigTests(unittest.TestCase):
    def test_env_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(env={'VK_TOKEN': 'tok', 'VK_GROUP_ID': '123',
                                   'ADMIN_IDS': '1, 2;3'},
                              base_dir=Path(tmp))
            self.assertEqual(cfg.token, 'tok')
            self.assertEqual(cfg.group_id, 123)
            self.assertEqual(cfg.admin_ids, (1, 2, 3))
            self.assertEqual(cfg.db_path, Path(tmp) / 'data' / 'wcoin.sqlite3')
            self.assertEqual(cfg.api_version, '5.199')
            self.assertEqual(cfg.autodelete_seconds, 60)

    def test_autodelete_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(env={'VK_TOKEN': 't', 'VK_GROUP_ID': '1',
                                   'WCOIN_AUTODELETE_SECONDS': '15'},
                              base_dir=Path(tmp))
            self.assertEqual(cfg.autodelete_seconds, 15)

    def test_bot_token_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(env={'BOT_TOKEN': 'bt', 'GROUP_ID': '77'}, base_dir=Path(tmp))
            self.assertEqual(cfg.token, 'bt')
            self.assertEqual(cfg.group_id, 77)

    def test_missing_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ConfigError):
                    load_config(env={}, base_dir=Path(tmp))

    def test_missing_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ConfigError):
                    load_config(env={'VK_TOKEN': 'tok'}, base_dir=Path(tmp))

    def test_dotenv_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, '.env').write_text('VK_TOKEN=fromfile\nVK_GROUP_ID=42\n', encoding='utf-8')
            with mock.patch.dict(os.environ, {}, clear=True):
                cfg = load_config(env={}, base_dir=Path(tmp))
            self.assertEqual(cfg.token, 'fromfile')
            self.assertEqual(cfg.group_id, 42)


if __name__ == '__main__':
    unittest.main()
