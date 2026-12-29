# -*- coding: utf-8 -*-
"""Тесты чистой логики W-Coin."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from game import (  # noqa: E402
    KIND_HEADS,
    KIND_TAILS,
    day_msk,
    extract_screen_name,
    flip_coin,
    is_admin_command,
    is_profile_command,
    other_side,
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


class ProfileCommandTests(unittest.TestCase):
    def test_valid(self):
        for text in ('/коин', '!коин', 'коин', '/коины', '!коины', 'коины',
                     '/монетка', '!монетка', 'монетка',
                     '/КОИН', '  !монетка  ', '  КОИНЫ  '):
            self.assertTrue(is_profile_command(text), repr(text))

    def test_invalid(self):
        for text in ('/коин все', '/коин!', 'коиныч', 'монетка?', '', None, '/coin',
                     '/коины 2', 'коин коин'):
            self.assertFalse(is_profile_command(text), repr(text))


class TransferCommandTests(unittest.TestCase):
    def test_mention(self):
        self.assertEqual(parse_transfer_command('/перевод [id123|Иван] 50'), (123, 50))

    def test_link(self):
        self.assertEqual(parse_transfer_command('/перевод https://vk.com/id555 100'), (555, 100))
        self.assertEqual(parse_transfer_command('!перевод vk.com/id555 100'), (555, 100))

    def test_id(self):
        self.assertEqual(parse_transfer_command('/перевод id777 25'), (777, 25))

    def test_invalid(self):
        for text in ('/перевод', '/перевод 50', '/перевод [id123|Иван]', '/перевод Вася 50',
                     '', None, 'перевод id1 5'):
            self.assertIsNone(parse_transfer_command(text), repr(text))


class AmountTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_amount('50'), 50)
        self.assertEqual(parse_amount('  5 '), 5)

    def test_invalid(self):
        for text in ('0', '-5', 'abc', '5.5', '', None, '50 W-Coin'):
            self.assertIsNone(parse_amount(text), repr(text))


class AdminParseTests(unittest.TestCase):
    def test_user_ref(self):
        self.assertEqual(parse_user_ref('[id123|Иван]'), 123)
        self.assertEqual(parse_user_ref('https://vk.com/id555'), 555)
        self.assertEqual(parse_user_ref('id777'), 777)
        self.assertEqual(parse_user_ref(' 222 '), 222)
        for text in ('Вася', '0', '', None, '-5'):
            self.assertIsNone(parse_user_ref(text), repr(text))

    def test_admin_command(self):
        for text in ('админ', '/админ', '!админ', 'ADMIN', '  админ '):
            self.assertTrue(is_admin_command(text), repr(text))
        for text in ('админка', '/админ все', 'admin1', '', None):
            self.assertFalse(is_admin_command(text), repr(text))

    def test_topup_command(self):
        self.assertEqual(parse_topup_command('!пополнить 50'), 50)
        self.assertEqual(parse_topup_command('/пополнить 1'), 1)
        self.assertEqual(parse_topup_command('  !ПОПОЛНИТЬ  200 '), 200)
        for text in ('пополнить 50', '!пополнить', '!пополнить 0', '!пополнить -5',
                     '!пополнить 50 60', '!пополнить пятьдесят', '', None):
            self.assertIsNone(parse_topup_command(text), repr(text))

    def test_writeoff_command(self):
        self.assertEqual(parse_writeoff_command('!списать 50'), 50)
        self.assertEqual(parse_writeoff_command('/списать 1'), 1)
        self.assertEqual(parse_writeoff_command('  !СПИСАТЬ  200 '), 200)
        for text in ('списать 50', '!списать', '!списать 0', '!списать -5',
                     '!списать 50 60', '!списать пятьдесят', '', None):
            self.assertIsNone(parse_writeoff_command(text), repr(text))

    def test_extract_screen_name(self):
        self.assertEqual(extract_screen_name('syt_nick'), 'syt_nick')
        self.assertEqual(extract_screen_name('@syt_nick'), 'syt_nick')
        self.assertEqual(extract_screen_name('https://vk.ru/syt_nick'), 'syt_nick')
        self.assertEqual(extract_screen_name('vk.com/syt_nick'), 'syt_nick')
        self.assertEqual(extract_screen_name('https://m.vk.com/woimelgear5?x=1'),
                         'woimelgear5')
        self.assertEqual(extract_screen_name('vk.me/syt_nick'), 'syt_nick')
        self.assertEqual(extract_screen_name('@n.sytnik2000'), 'n.sytnik2000')
        for text in ('12345', 'https://vk.com/id222', 'vk.com/id222', '[id222|Мария]',
                     'не пойми что', '', None):
            self.assertIsNone(extract_screen_name(text), repr(text))

    def test_balance_command(self):
        self.assertEqual(parse_balance_command('/баланс [id222|Мария]'), 222)
        self.assertEqual(parse_balance_command('!баланс https://vk.com/id555'), 555)
        self.assertEqual(parse_balance_command('/баланс 222'), 222)
        for text in ('/баланс', '/баланс Вася', 'баланс id1', '', None):
            self.assertIsNone(parse_balance_command(text), repr(text))

    def test_top_command(self):
        self.assertEqual(parse_top_command('/топ коин'), 'chat')
        self.assertEqual(parse_top_command('!топ коин'), 'chat')
        self.assertEqual(parse_top_command('  /ТОП  КОИН  '), 'chat')
        self.assertEqual(parse_top_command('/топ коин общий'), 'global')
        self.assertEqual(parse_top_command('!топ коин все'), 'global')
        self.assertEqual(parse_top_command('/топ коин всё'), 'global')
        for text in ('/топ', 'топ', '/топ 5', '/топ коин 5', '/топ общий', '/топ все',
                     '/топ коин общий все', '/топик', '', None):
            self.assertIsNone(parse_top_command(text), repr(text))

    def test_global_top_command(self):
        for text in ('!общий коин', '/общий коин', 'общий коин',
                     '  !ОБЩИЙ  КОИН  ', '/общий коины', '!общий топ', 'общий топ коин',
                     '/общий топ коины'):
            self.assertTrue(parse_global_top_command(text), repr(text))
        for text in ('общий', 'общий 5', 'общий коин 5', '/общий', 'общий топ все',
                     '/топ коин общий', 'общие коины', '', None):
            self.assertFalse(parse_global_top_command(text), repr(text))


class FlipTests(unittest.TestCase):
    class Rng:
        def __init__(self, values):
            self.values = list(values)

        def random(self):
            return self.values.pop(0)

    def test_edge(self):
        self.assertEqual(flip_coin(self.Rng([0.005, 0.1])), 'edge')

    def test_no_edge_when_disallowed(self):
        # Без «ребра» первый random() сразу определяет сторону.
        self.assertEqual(flip_coin(self.Rng([0.005]), allow_edge=False), 'heads')
        self.assertEqual(flip_coin(self.Rng([0.9]), allow_edge=False), 'tails')

    def test_heads(self):
        self.assertEqual(flip_coin(self.Rng([0.5, 0.1])), 'heads')

    def test_tails(self):
        self.assertEqual(flip_coin(self.Rng([0.5, 0.9])), 'tails')

    def test_heads_chance(self):
        self.assertEqual(flip_coin(self.Rng([0.9]), allow_edge=False, heads_chance=100), 'heads')
        self.assertEqual(flip_coin(self.Rng([0.0]), allow_edge=False, heads_chance=0), 'tails')
        self.assertEqual(flip_coin(self.Rng([0.74]), allow_edge=False, heads_chance=75), 'heads')
        self.assertEqual(flip_coin(self.Rng([0.75]), allow_edge=False, heads_chance=75), 'tails')
        # «Ребро» разыгрывается первым броском, сторона — по заданному шансу орла.
        self.assertEqual(flip_coin(self.Rng([0.5, 0.9]), allow_edge=True, heads_chance=100),
                         'heads')
        self.assertEqual(flip_coin(self.Rng([0.005, 0.9]), allow_edge=True, heads_chance=100),
                         'edge')

    def test_other_side(self):
        self.assertEqual(other_side(KIND_HEADS), KIND_TAILS)
        self.assertEqual(other_side(KIND_TAILS), KIND_HEADS)

    def test_day_msk(self):
        # 2026-01-01 22:00 UTC = 2026-01-02 01:00 MSK
        self.assertEqual(day_msk(1767304800), '2026-01-02')

    def test_week_start_day(self):
        # 2026-01-01 15:00 MSK (12:00 UTC): окно — 7 дней, включая сегодня → 2025-12-26.
        self.assertEqual(week_start_day(1767268800), '2025-12-26')
        # Последний день окна доступен и «завтра» — окно сдвигается на день.
        self.assertEqual(week_start_day(1767268800 + 86400), '2025-12-27')


if __name__ == '__main__':
    unittest.main()
