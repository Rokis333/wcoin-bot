# -*- coding: utf-8 -*-
"""Хранилище «W-Coin» на SQLite: кошельки по беседам, бонусы, игры, переводы."""

from __future__ import annotations

import sqlite3
from pathlib import Path


class Storage:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        c = self._conn
        c.execute('PRAGMA journal_mode=DELETE')
        c.execute('PRAGMA synchronous=FULL')
        c.execute('PRAGMA busy_timeout=5000')
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS wallets (
                peer_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                balance INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (peer_id, user_id)
            )
            '''
        )
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS earned (
                peer_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                day     TEXT NOT NULL,
                amount  INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (peer_id, user_id, day)
            )
            '''
        )
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS msg_state (
                peer_id  INTEGER NOT NULL,
                user_id  INTEGER NOT NULL,
                counter  INTEGER NOT NULL DEFAULT 0,
                last_text TEXT,
                PRIMARY KEY (peer_id, user_id)
            )
            '''
        )
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS games (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                peer_id     INTEGER NOT NULL,
                creator_id  INTEGER NOT NULL,
                side        TEXT NOT NULL,
                stake       INTEGER NOT NULL,
                status      TEXT NOT NULL DEFAULT 'open',
                opponent_id INTEGER,
                result      TEXT,
                winner_id   INTEGER,
                message_id  INTEGER,
                created_at  INTEGER NOT NULL,
                finished_at INTEGER
            )
            '''
        )
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS users (
                user_id    INTEGER PRIMARY KEY,
                first_name TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
            '''
        )
        # Единственное сообщение-сценарий пользователя в беседе (cmid).
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS flow_messages (
                peer_id    INTEGER NOT NULL,
                user_id    INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                updated_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (peer_id, user_id)
            )
            '''
        )
        # Очередь автоудаления сообщений бота в беседах.
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS delete_queue (
                peer_id    INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                delete_at  INTEGER NOT NULL,
                PRIMARY KEY (peer_id, message_id)
            )
            '''
        )
        # Известные боту беседы (для списка бесед в админ-панели).
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS chats (
                peer_id    INTEGER PRIMARY KEY,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            '''
        )
        # Настройки беседы: шанс орла (0..100) и «ребро» (вкл/выкл).
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS chat_settings (
                peer_id      INTEGER PRIMARY KEY,
                heads_chance INTEGER NOT NULL DEFAULT 50,
                edge_enabled INTEGER NOT NULL DEFAULT 1,
                updated_at   INTEGER NOT NULL DEFAULT 0,
                updated_by   INTEGER
            )
            '''
        )
        # Администраторы беседы, которым владелец открыл доступ к админ-панели.
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS chat_admins (
                peer_id  INTEGER NOT NULL,
                user_id  INTEGER NOT NULL,
                added_by INTEGER NOT NULL,
                added_at INTEGER NOT NULL,
                PRIMARY KEY (peer_id, user_id)
            )
            '''
        )
        # Сообщение-панель админки в ЛС (правится на месте, чтобы не плодить сообщения).
        c.execute(
            '''
            CREATE TABLE IF NOT EXISTS panel_messages (
                user_id    INTEGER PRIMARY KEY,
                message_id INTEGER NOT NULL,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            '''
        )
        c.commit()

    def close(self) -> None:
        self._conn.close()

    # --- баланс (отдельный для каждой беседы) ---

    def get_balance(self, peer_id: int, user_id: int) -> int:
        row = self._conn.execute(
            'SELECT balance FROM wallets WHERE peer_id = ? AND user_id = ?',
            (int(peer_id), int(user_id)),
        ).fetchone()
        return int(row['balance']) if row else 0

    def add_balance(self, peer_id: int, user_id: int, delta: int) -> int:
        new = self.get_balance(peer_id, user_id) + int(delta)
        self._conn.execute(
            'INSERT INTO wallets (peer_id, user_id, balance) VALUES (?, ?, ?) '
            'ON CONFLICT(peer_id, user_id) DO UPDATE SET balance = excluded.balance',
            (int(peer_id), int(user_id), new),
        )
        self._conn.commit()
        return new

    def try_hold(self, peer_id: int, user_id: int, amount: int) -> bool:
        """Списывает ставку, если средств достаточно."""
        amount = int(amount)
        if amount <= 0:
            return False
        bal = self.get_balance(peer_id, user_id)
        if bal < amount:
            return False
        self._conn.execute(
            'UPDATE wallets SET balance = ? WHERE peer_id = ? AND user_id = ?',
            (bal - amount, int(peer_id), int(user_id)),
        )
        self._conn.commit()
        return True

    # --- заработано за день ---

    def get_earned(self, peer_id: int, user_id: int, day: str) -> int:
        row = self._conn.execute(
            'SELECT amount FROM earned WHERE peer_id = ? AND user_id = ? AND day = ?',
            (int(peer_id), int(user_id), str(day)),
        ).fetchone()
        return int(row['amount']) if row else 0

    def add_earned(self, peer_id: int, user_id: int, day: str, amount: int) -> int:
        new = self.get_earned(peer_id, user_id, day) + int(amount)
        self._conn.execute(
            'INSERT INTO earned (peer_id, user_id, day, amount) VALUES (?, ?, ?, ?) '
            'ON CONFLICT(peer_id, user_id, day) DO UPDATE SET amount = excluded.amount',
            (int(peer_id), int(user_id), str(day), new),
        )
        self._conn.commit()
        return new

    # --- счётчик сообщений и бонус ---

    def bump_message(self, peer_id: int, user_id: int, text: str) -> bool:
        """Учитывает сообщение; True, если начислен бонус (каждые 10 сообщений)."""
        row = self._conn.execute(
            'SELECT counter, last_text FROM msg_state WHERE peer_id = ? AND user_id = ?',
            (int(peer_id), int(user_id)),
        ).fetchone()
        counter = int(row['counter']) if row else 0
        last = row['last_text'] if row else None
        if last == text:
            return False
        counter += 1
        bonus = False
        if counter >= 10:
            counter = 0
            bonus = True
        self._conn.execute(
            'INSERT INTO msg_state (peer_id, user_id, counter, last_text) VALUES (?, ?, ?, ?) '
            'ON CONFLICT(peer_id, user_id) DO UPDATE SET '
            'counter = excluded.counter, last_text = excluded.last_text',
            (int(peer_id), int(user_id), counter, text),
        )
        self._conn.commit()
        return bonus

    # --- игры ---

    def create_game(self, peer_id: int, creator_id: int, side: str, stake: int,
                    now: int) -> int | None:
        """Создаёт открытую игру и сразу списывает ставку создателя."""
        stake = int(stake)
        if self.get_balance(peer_id, creator_id) < stake:
            return None
        if not self.try_hold(peer_id, creator_id, stake):
            return None
        cur = self._conn.execute(
            'INSERT INTO games (peer_id, creator_id, side, stake, created_at) '
            'VALUES (?, ?, ?, ?, ?)',
            (int(peer_id), int(creator_id), str(side), stake, int(now)),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def get_game(self, game_id: int) -> dict | None:
        row = self._conn.execute('SELECT * FROM games WHERE id = ?', (int(game_id),)).fetchone()
        return dict(row) if row else None

    def set_game_message(self, game_id: int, message_id: int) -> None:
        self._conn.execute(
            'UPDATE games SET message_id = ? WHERE id = ?', (int(message_id), int(game_id))
        )
        self._conn.commit()

    def has_open_game(self, peer_id: int, creator_id: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM games WHERE peer_id = ? AND creator_id = ? AND status = 'open' LIMIT 1",
            (int(peer_id), int(creator_id)),
        ).fetchone()
        return row is not None

    def finish_game(self, game_id: int, result: str, winner_id: int | None, now: int) -> None:
        self._conn.execute(
            "UPDATE games SET status = 'finished', result = ?, winner_id = ?, finished_at = ? "
            'WHERE id = ?',
            (result, winner_id, int(now), int(game_id)),
        )
        self._conn.commit()

    def cancel_game(self, game_id: int, now: int, refund: bool = True) -> bool:
        """Отменяет открытую игру и возвращает ставку создателю."""
        row = self.get_game(game_id)
        if row is None or row['status'] != 'open':
            return False
        self._conn.execute(
            "UPDATE games SET status = 'cancelled', finished_at = ? WHERE id = ?",
            (int(now), int(game_id)),
        )
        if refund:
            cur = self.get_balance(row['peer_id'], row['creator_id']) + int(row['stake'])
            self._conn.execute(
                'UPDATE wallets SET balance = ? WHERE peer_id = ? AND user_id = ?',
                (cur, int(row['peer_id']), int(row['creator_id'])),
            )
        self._conn.commit()
        return True

    def cancel_games_by_message(self, peer_id: int, message_id: int, now: int) -> list[int]:
        """Отменяет открытые игры, привязанные к сообщению (с возвратом ставки)."""
        rows = self._conn.execute(
            "SELECT id FROM games WHERE status = 'open' AND peer_id = ? AND message_id = ?",
            (int(peer_id), int(message_id)),
        ).fetchall()
        out: list[int] = []
        for row in rows:
            gid = int(row['id'])
            if self.cancel_game(gid, now, refund=True):
                out.append(gid)
        return out

    def expire_games(self, now: int, ttl: int) -> list[int]:
        """Отменяет открытые игры старше ttl секунд; возвращает их id."""
        rows = self._conn.execute(
            "SELECT id FROM games WHERE status = 'open' AND created_at <= ?",
            (int(now) - int(ttl),),
        ).fetchall()
        out = []
        for row in rows:
            gid = int(row['id'])
            if self.cancel_game(gid, now, refund=True):
                out.append(gid)
        return out

    # --- переводы ---

    def transfer(self, peer_id: int, from_user: int, to_user: int, amount: int) -> bool:
        amount = int(amount)
        if amount <= 0 or int(from_user) == int(to_user):
            return False
        if self.get_balance(peer_id, from_user) < amount:
            return False
        self._conn.execute(
            'UPDATE wallets SET balance = balance - ? WHERE peer_id = ? AND user_id = ?',
            (amount, int(peer_id), int(from_user)),
        )
        self._conn.execute(
            'INSERT INTO wallets (peer_id, user_id, balance) VALUES (?, ?, ?) '
            'ON CONFLICT(peer_id, user_id) DO UPDATE SET balance = balance + excluded.balance',
            (int(peer_id), int(to_user), amount),
        )
        self._conn.commit()
        return True

    # --- админ-панель ---

    def list_user_wallets(self, user_id: int) -> list[tuple[int, int]]:
        """Беседы пользователя с ненулевым балансом: [(peer_id, balance)]."""
        rows = self._conn.execute(
            'SELECT peer_id, balance FROM wallets '
            'WHERE user_id = ? AND balance != 0 ORDER BY balance DESC, peer_id',
            (int(user_id),),
        ).fetchall()
        return [(int(r['peer_id']), int(r['balance'])) for r in rows]

    def list_open_games(self, limit: int = 10) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM games WHERE status = 'open' ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]

    def top_chat_balances(self, peer_id: int, limit: int = 10) -> list[tuple[int, int]]:
        """Топ участников беседы по балансу W-Coin (за всё время)."""
        rows = self._conn.execute(
            'SELECT user_id, balance FROM wallets '
            'WHERE peer_id = ? AND balance > 0 ORDER BY balance DESC, user_id LIMIT ?',
            (int(peer_id), int(limit)),
        ).fetchall()
        return [(int(r['user_id']), int(r['balance'])) for r in rows]

    def top_balances(self, limit: int = 5) -> list[tuple[int, int]]:
        """Топ пользователей по суммарному балансу во всех беседах."""
        rows = self._conn.execute(
            'SELECT user_id, SUM(balance) AS total FROM wallets '
            'GROUP BY user_id HAVING total > 0 ORDER BY total DESC LIMIT ?',
            (int(limit),),
        ).fetchall()
        return [(int(r['user_id']), int(r['total'])) for r in rows]

    def top_earned_since(self, since_day: str, limit: int = 10) -> list[tuple[int, int]]:
        """Общий топ по заработанному с дня since_day (включительно), все беседы."""
        rows = self._conn.execute(
            'SELECT user_id, SUM(amount) AS total FROM earned '
            'WHERE day >= ? GROUP BY user_id HAVING total > 0 '
            'ORDER BY total DESC, user_id ASC LIMIT ?',
            (str(since_day), int(limit)),
        ).fetchall()
        return [(int(r['user_id']), int(r['total'])) for r in rows]

    def top_chat_earned_since(self, peer_id: int, since_day: str,
                              limit: int = 10) -> list[tuple[int, int]]:
        """Топ беседы по заработанному с дня since_day (включительно)."""
        rows = self._conn.execute(
            'SELECT user_id, SUM(amount) AS total FROM earned '
            'WHERE peer_id = ? AND day >= ? GROUP BY user_id HAVING total > 0 '
            'ORDER BY total DESC, user_id ASC LIMIT ?',
            (int(peer_id), str(since_day), int(limit)),
        ).fetchall()
        return [(int(r['user_id']), int(r['total'])) for r in rows]

    def count_stats(self, day: str) -> dict:
        def one(sql: str, params: tuple = ()) -> int:
            return int(self._conn.execute(sql, params).fetchone()[0])

        games = {
            str(r['status']): int(r['n'])
            for r in self._conn.execute(
                'SELECT status, COUNT(*) AS n FROM games GROUP BY status'
            ).fetchall()
        }
        return {
            'users': one('SELECT COUNT(DISTINCT user_id) FROM wallets'),
            'chats': one('SELECT COUNT(DISTINCT peer_id) FROM wallets'),
            'total_balance': one('SELECT COALESCE(SUM(balance), 0) FROM wallets'),
            'games_total': sum(games.values()),
            'games_open': games.get('open', 0),
            'games_finished': games.get('finished', 0),
            'games_cancelled': games.get('cancelled', 0),
            'earned_today': one(
                'SELECT COALESCE(SUM(amount), 0) FROM earned WHERE day = ?', (str(day),)
            ),
        }

    # --- беседы, их настройки и делегированные админы ---

    def touch_chat(self, peer_id: int, now: int) -> None:
        """Запоминает беседу, в которой бот получал сообщения."""
        self._conn.execute(
            'INSERT INTO chats (peer_id, updated_at) VALUES (?, ?) '
            'ON CONFLICT(peer_id) DO UPDATE SET updated_at = excluded.updated_at',
            (int(peer_id), int(now)),
        )
        self._conn.commit()

    def list_chats(self, limit: int = 50) -> list[int]:
        """Беседы, известные боту: из таблицы chats и по кошелькам."""
        rows = self._conn.execute(
            'SELECT peer_id FROM chats '
            'UNION SELECT DISTINCT peer_id FROM wallets WHERE peer_id >= 2000000000 '
            'ORDER BY peer_id LIMIT ?',
            (int(limit),),
        ).fetchall()
        return [int(r['peer_id']) for r in rows]

    def get_chat_settings(self, peer_id: int) -> tuple[int, bool]:
        """(шанс орла в процентах, включено ли «ребро»); по умолчанию 50 и True."""
        row = self._conn.execute(
            'SELECT heads_chance, edge_enabled FROM chat_settings WHERE peer_id = ?',
            (int(peer_id),),
        ).fetchone()
        if row is None:
            return 50, True
        return max(0, min(100, int(row['heads_chance']))), bool(row['edge_enabled'])

    def set_heads_chance(self, peer_id: int, chance: int, updated_by: int, now: int) -> None:
        chance = max(0, min(100, int(chance)))
        self._conn.execute(
            'INSERT INTO chat_settings (peer_id, heads_chance, updated_at, updated_by) '
            'VALUES (?, ?, ?, ?) '
            'ON CONFLICT(peer_id) DO UPDATE SET heads_chance = excluded.heads_chance, '
            'updated_at = excluded.updated_at, updated_by = excluded.updated_by',
            (int(peer_id), chance, int(now), int(updated_by)),
        )
        self._conn.commit()

    def set_edge_enabled(self, peer_id: int, enabled: bool, updated_by: int, now: int) -> None:
        self._conn.execute(
            'INSERT INTO chat_settings (peer_id, edge_enabled, updated_at, updated_by) '
            'VALUES (?, ?, ?, ?) '
            'ON CONFLICT(peer_id) DO UPDATE SET edge_enabled = excluded.edge_enabled, '
            'updated_at = excluded.updated_at, updated_by = excluded.updated_by',
            (int(peer_id), 1 if enabled else 0, int(now), int(updated_by)),
        )
        self._conn.commit()

    def get_chat_admins(self, peer_id: int) -> list[int]:
        """ID администраторов беседы, которым владелец открыл доступ к панели."""
        rows = self._conn.execute(
            'SELECT user_id FROM chat_admins WHERE peer_id = ? ORDER BY added_at, user_id',
            (int(peer_id),),
        ).fetchall()
        return [int(r['user_id']) for r in rows]

    def is_chat_admin(self, peer_id: int, user_id: int) -> bool:
        row = self._conn.execute(
            'SELECT 1 FROM chat_admins WHERE peer_id = ? AND user_id = ? LIMIT 1',
            (int(peer_id), int(user_id)),
        ).fetchone()
        return row is not None

    def add_chat_admin(self, peer_id: int, user_id: int, added_by: int, now: int) -> bool:
        cur = self._conn.execute(
            'INSERT OR IGNORE INTO chat_admins (peer_id, user_id, added_by, added_at) '
            'VALUES (?, ?, ?, ?)',
            (int(peer_id), int(user_id), int(added_by), int(now)),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def remove_chat_admin(self, peer_id: int, user_id: int) -> bool:
        cur = self._conn.execute(
            'DELETE FROM chat_admins WHERE peer_id = ? AND user_id = ?',
            (int(peer_id), int(user_id)),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def get_panel_message(self, user_id: int) -> int | None:
        """ID сообщения-панели админки в ЛС пользователя (если уже отправлялось)."""
        row = self._conn.execute(
            'SELECT message_id FROM panel_messages WHERE user_id = ?', (int(user_id),)
        ).fetchone()
        return int(row['message_id']) if row else None

    def set_panel_message(self, user_id: int, message_id: int, now: int) -> None:
        mid = int(message_id)
        if mid <= 0:
            return
        self._conn.execute(
            'INSERT INTO panel_messages (user_id, message_id, updated_at) VALUES (?, ?, ?) '
            'ON CONFLICT(user_id) DO UPDATE SET message_id = excluded.message_id, '
            'updated_at = excluded.updated_at',
            (int(user_id), mid, int(now)),
        )
        self._conn.commit()

    def clear_panel_message(self, user_id: int) -> None:
        self._conn.execute('DELETE FROM panel_messages WHERE user_id = ?', (int(user_id),))
        self._conn.commit()

    # --- сообщение-сценарий и очередь автоудаления ---

    def set_flow_message(self, peer_id: int, user_id: int, message_id: int, now: int = 0) -> None:
        mid = int(message_id)
        if mid <= 0:
            return
        self._conn.execute(
            'INSERT INTO flow_messages (peer_id, user_id, message_id, updated_at) '
            'VALUES (?, ?, ?, ?) ON CONFLICT(peer_id, user_id) DO UPDATE SET '
            'message_id = excluded.message_id, updated_at = excluded.updated_at',
            (int(peer_id), int(user_id), mid, int(now)),
        )
        self._conn.commit()

    def get_flow_message(self, peer_id: int, user_id: int) -> int | None:
        row = self._conn.execute(
            'SELECT message_id FROM flow_messages WHERE peer_id = ? AND user_id = ?',
            (int(peer_id), int(user_id)),
        ).fetchone()
        return int(row['message_id']) if row else None

    def clear_flow_message(self, peer_id: int, user_id: int) -> None:
        self._conn.execute(
            'DELETE FROM flow_messages WHERE peer_id = ? AND user_id = ?',
            (int(peer_id), int(user_id)),
        )
        self._conn.commit()

    def clear_flow_by_message(self, peer_id: int, message_id: int) -> None:
        self._conn.execute(
            'DELETE FROM flow_messages WHERE peer_id = ? AND message_id = ?',
            (int(peer_id), int(message_id)),
        )
        self._conn.commit()

    def schedule_delete(self, peer_id: int, message_id: int, delete_at: int) -> None:
        mid = int(message_id)
        if mid <= 0:
            return
        self._conn.execute(
            'INSERT INTO delete_queue (peer_id, message_id, delete_at) VALUES (?, ?, ?) '
            'ON CONFLICT(peer_id, message_id) DO UPDATE SET delete_at = excluded.delete_at',
            (int(peer_id), mid, int(delete_at)),
        )
        self._conn.commit()

    def cancel_delete(self, peer_id: int, message_id: int) -> None:
        self._conn.execute(
            'DELETE FROM delete_queue WHERE peer_id = ? AND message_id = ?',
            (int(peer_id), int(message_id)),
        )
        self._conn.commit()

    def pending_deletions(self) -> list[tuple[int, int, int]]:
        rows = self._conn.execute(
            'SELECT peer_id, message_id, delete_at FROM delete_queue ORDER BY delete_at, message_id'
        ).fetchall()
        return [(int(r['peer_id']), int(r['message_id']), int(r['delete_at'])) for r in rows]

    def take_due_deletions(self, now: int, limit: int = 50) -> list[tuple[int, int]]:
        rows = self._conn.execute(
            'SELECT peer_id, message_id FROM delete_queue WHERE delete_at <= ? '
            'ORDER BY delete_at LIMIT ?',
            (int(now), int(limit)),
        ).fetchall()
        out = [(int(r['peer_id']), int(r['message_id'])) for r in rows]
        for peer_id, message_id in out:
            self._conn.execute(
                'DELETE FROM delete_queue WHERE peer_id = ? AND message_id = ?',
                (peer_id, message_id),
            )
        self._conn.commit()
        return out

    # --- кэш имён ---

    def get_user(self, user_id: int) -> tuple[str | None, int | None]:
        row = self._conn.execute(
            'SELECT first_name, updated_at FROM users WHERE user_id = ?', (int(user_id),)
        ).fetchone()
        if row is None:
            return None, None
        return str(row['first_name']), int(row['updated_at'])

    def get_user_name(self, user_id: int) -> str | None:
        name, _ = self.get_user(user_id)
        return name

    def save_user_name(self, user_id: int, first_name: str, now: int) -> None:
        self._conn.execute(
            'INSERT INTO users (user_id, first_name, updated_at) VALUES (?, ?, ?) '
            'ON CONFLICT(user_id) DO UPDATE SET '
            'first_name = excluded.first_name, updated_at = excluded.updated_at',
            (int(user_id), str(first_name), int(now)),
        )
        self._conn.commit()
