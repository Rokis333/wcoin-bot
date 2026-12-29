# -*- coding: utf-8 -*-
"""Тесты SQLite-хранилища W-Coin."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storage import Storage  # noqa: E402

PEER_A = 2_000_000_001
PEER_B = 2_000_000_002


class StorageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 'nested' / 'wcoin.sqlite3'
        self.storage = Storage(self.db_path)
        self.addCleanup(self.storage.close)

    def test_balance_default_and_add(self):
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 0)
        self.assertEqual(self.storage.add_balance(PEER_A, 111, 10), 10)
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 10)
        self.assertEqual(self.storage.get_balance(PEER_B, 111), 0, 'баланс отдельный в каждой беседе')

    def test_try_hold(self):
        self.storage.add_balance(PEER_A, 111, 10)
        self.assertTrue(self.storage.try_hold(PEER_A, 111, 5))
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 5)
        self.assertFalse(self.storage.try_hold(PEER_A, 111, 6))
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 5)

    def test_earned_today(self):
        self.assertEqual(self.storage.get_earned(PEER_A, 111, '2026-01-01'), 0)
        self.storage.add_earned(PEER_A, 111, '2026-01-01', 3)
        self.storage.add_earned(PEER_A, 111, '2026-01-01', 4)
        self.assertEqual(self.storage.get_earned(PEER_A, 111, '2026-01-01'), 7)
        self.assertEqual(self.storage.get_earned(PEER_A, 111, '2026-01-02'), 0)

    def test_bonus_every_ten_messages(self):
        results = [self.storage.bump_message(PEER_A, 111, f'msg {i}') for i in range(1, 11)]
        self.assertEqual(results, [False] * 9 + [True])
        results = [self.storage.bump_message(PEER_A, 111, f'msg2 {i}') for i in range(1, 11)]
        self.assertEqual(results, [False] * 9 + [True])

    def test_duplicate_consecutive_not_counted(self):
        results = []
        for _ in range(15):
            results.append(self.storage.bump_message(PEER_A, 111, 'спам'))
        self.assertNotIn(True, results)
        self.assertEqual(self.storage.bump_message(PEER_A, 111, 'другое'), False)

    def test_create_game_holds_stake(self):
        self.storage.add_balance(PEER_A, 111, 100)
        gid = self.storage.create_game(PEER_A, 111, 'heads', 50, 1000)
        self.assertIsNotNone(gid)
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 50)
        self.assertTrue(self.storage.has_open_game(PEER_A, 111))
        game = self.storage.get_game(gid)
        self.assertEqual(game['status'], 'open')
        self.assertEqual(game['stake'], 50)
        self.assertIsNone(self.storage.create_game(PEER_A, 111, 'tails', 70, 1000))

    def test_cancel_game_refunds(self):
        self.storage.add_balance(PEER_A, 111, 100)
        gid = self.storage.create_game(PEER_A, 111, 'heads', 50, 1000)
        self.assertTrue(self.storage.cancel_game(gid, 1100))
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 100)
        self.assertEqual(self.storage.get_game(gid)['status'], 'cancelled')
        self.assertFalse(self.storage.cancel_game(gid, 1200))

    def test_expire_games(self):
        self.storage.add_balance(PEER_A, 111, 100)
        gid = self.storage.create_game(PEER_A, 111, 'heads', 50, 1000)
        self.assertEqual(self.storage.expire_games(1000 + 601, 600), [gid])
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 100)
        self.assertEqual(self.storage.expire_games(1000 + 602, 600), [])

    def test_transfer(self):
        self.storage.add_balance(PEER_A, 111, 100)
        self.assertTrue(self.storage.transfer(PEER_A, 111, 222, 30))
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 70)
        self.assertEqual(self.storage.get_balance(PEER_A, 222), 30)
        self.assertEqual(self.storage.get_balance(PEER_B, 111), 0)
        self.assertFalse(self.storage.transfer(PEER_A, 111, 222, 71))
        self.assertFalse(self.storage.transfer(PEER_A, 111, 111, 5))

    def test_user_cache(self):
        self.assertEqual(self.storage.get_user(111), (None, None))
        self.storage.save_user_name(111, 'Иван', 10)
        self.storage.save_user_name(111, 'Пётр', 20)
        self.assertEqual(self.storage.get_user(111), ('Пётр', 20))

    def test_top_chat_balances(self):
        self.storage.add_balance(PEER_A, 111, 30)
        self.storage.add_balance(PEER_A, 222, 100)
        self.storage.add_balance(PEER_A, 333, 0)
        self.storage.add_balance(PEER_B, 111, 500)
        self.assertEqual(self.storage.top_chat_balances(PEER_A, 10), [(222, 100), (111, 30)])
        self.assertEqual(self.storage.top_chat_balances(PEER_A, 1), [(222, 100)])
        self.assertEqual(self.storage.top_chat_balances(PEER_B, 10), [(111, 500)])

    def test_top_earned_since_global_and_chat(self):
        # Свежие дни (в окне) и старый день (вне окна).
        self.storage.add_earned(PEER_A, 111, '2025-12-26', 5)
        self.storage.add_earned(PEER_A, 222, '2025-12-30', 7)
        self.storage.add_earned(PEER_B, 222, '2026-01-01', 4)   # 222: 7 + 4 = 11
        self.storage.add_earned(PEER_B, 111, '2026-01-01', 3)   # 111: 5 + 3 = 8
        self.storage.add_earned(PEER_A, 333, '2025-12-01', 50)  # старее окна — не считается
        self.assertEqual(self.storage.top_earned_since('2025-12-26', 10),
                         [(222, 11), (111, 8)])
        self.assertEqual(self.storage.top_earned_since('2025-12-26', 1), [(222, 11)])
        self.assertEqual(self.storage.top_earned_since('2025-12-27', 10), [(222, 11), (111, 3)])
        self.assertEqual(self.storage.top_chat_earned_since(PEER_A, '2025-12-26', 10),
                         [(222, 7), (111, 5)])
        self.assertEqual(self.storage.top_chat_earned_since(PEER_A, '2026-01-01', 10), [])

    def test_cancel_games_by_message(self):
        self.storage.add_balance(PEER_A, 111, 100)
        gid = self.storage.create_game(PEER_A, 111, 'heads', 50, 1000)
        self.storage.set_game_message(gid, 700)
        self.assertEqual(self.storage.cancel_games_by_message(PEER_A, 999, 1100), [])
        self.assertEqual(self.storage.cancel_games_by_message(PEER_A, 700, 1100), [gid])
        self.assertEqual(self.storage.get_game(gid)['status'], 'cancelled')
        self.assertEqual(self.storage.get_balance(PEER_A, 111), 100)
        self.assertEqual(self.storage.cancel_games_by_message(PEER_A, 700, 1200), [])

    def test_flow_message(self):
        self.assertIsNone(self.storage.get_flow_message(PEER_A, 111))
        self.storage.set_flow_message(PEER_A, 111, 501, 100)
        self.assertEqual(self.storage.get_flow_message(PEER_A, 111), 501)
        self.storage.set_flow_message(PEER_A, 111, 502, 200)
        self.assertEqual(self.storage.get_flow_message(PEER_A, 111), 502)
        self.storage.set_flow_message(PEER_A, 111, 0, 300)  # 0 игнорируется
        self.assertEqual(self.storage.get_flow_message(PEER_A, 111), 502)
        self.storage.clear_flow_by_message(PEER_A, 999)
        self.assertEqual(self.storage.get_flow_message(PEER_A, 111), 502)
        self.storage.clear_flow_by_message(PEER_A, 502)
        self.assertIsNone(self.storage.get_flow_message(PEER_A, 111))
        self.storage.set_flow_message(PEER_B, 111, 600, 100)
        self.storage.clear_flow_message(PEER_B, 111)
        self.assertIsNone(self.storage.get_flow_message(PEER_B, 111))

    def test_chat_settings_defaults_and_update(self):
        self.assertEqual(self.storage.get_chat_settings(PEER_A), (50, True))
        self.storage.set_heads_chance(PEER_A, 100, 111, 1000)
        self.assertEqual(self.storage.get_chat_settings(PEER_A), (100, True))
        self.storage.set_edge_enabled(PEER_A, False, 111, 1001)
        self.assertEqual(self.storage.get_chat_settings(PEER_A), (100, False))
        self.assertEqual(self.storage.get_chat_settings(PEER_B), (50, True),
                         'настройки отдельные для каждой беседы')
        self.storage.set_heads_chance(PEER_A, 0, 111, 1002)
        self.assertEqual(self.storage.get_chat_settings(PEER_A), (0, False))

    def test_chat_admins_add_remove(self):
        self.assertFalse(self.storage.is_chat_admin(PEER_A, 222))
        self.assertTrue(self.storage.add_chat_admin(PEER_A, 222, 111, 1000))
        self.assertFalse(self.storage.add_chat_admin(PEER_A, 222, 111, 1001))
        self.assertTrue(self.storage.is_chat_admin(PEER_A, 222))
        self.assertEqual(self.storage.get_chat_admins(PEER_A), [222])
        self.assertFalse(self.storage.is_chat_admin(PEER_B, 222))
        self.assertTrue(self.storage.remove_chat_admin(PEER_A, 222))
        self.assertFalse(self.storage.remove_chat_admin(PEER_A, 222))
        self.assertEqual(self.storage.get_chat_admins(PEER_A), [])

    def test_touch_and_list_chats(self):
        self.storage.touch_chat(PEER_B, 1000)
        self.storage.touch_chat(PEER_A, 1001)
        self.assertEqual(self.storage.list_chats(), [PEER_A, PEER_B])
        # беседа с кошельком, но без touch_chat, тоже попадает в список
        self.storage.add_balance(2_000_000_009, 111, 5)
        self.assertIn(2_000_000_009, self.storage.list_chats())

    def test_panel_messages(self):
        self.assertIsNone(self.storage.get_panel_message(111))
        self.storage.set_panel_message(111, 501, 1000)
        self.assertEqual(self.storage.get_panel_message(111), 501)
        self.storage.set_panel_message(111, 777, 1001)
        self.assertEqual(self.storage.get_panel_message(111), 777)
        self.assertIsNone(self.storage.get_panel_message(222))
        self.storage.clear_panel_message(111)
        self.assertIsNone(self.storage.get_panel_message(111))

    def test_delete_queue(self):
        self.assertEqual(self.storage.pending_deletions(), [])
        self.storage.schedule_delete(PEER_A, 501, 1160)
        self.storage.schedule_delete(PEER_A, 502, 1120)
        self.storage.schedule_delete(PEER_B, 601, 1300)
        self.assertEqual(len(self.storage.pending_deletions()), 3)
        self.assertEqual(self.storage.take_due_deletions(1119), [])
        self.assertEqual(self.storage.take_due_deletions(1120), [(PEER_A, 502)])
        self.assertEqual(self.storage.take_due_deletions(1160), [(PEER_A, 501)])
        self.assertEqual(self.storage.pending_deletions(), [(PEER_B, 601, 1300)])
        self.storage.schedule_delete(PEER_B, 601, 2000)  # перенос срока (upsert)
        self.assertEqual(self.storage.pending_deletions(), [(PEER_B, 601, 2000)])
        self.storage.cancel_delete(PEER_B, 601)
        self.assertEqual(self.storage.take_due_deletions(5000), [])


if __name__ == '__main__':
    unittest.main()
