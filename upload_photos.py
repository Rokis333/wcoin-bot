# -*- coding: utf-8 -*-
"""Загрузка картинок этапов W-Coin в ВК и запись assets/vk_photos.json.

Запуск:  python upload_photos.py
Нужен токен сообщества в VK_TOKEN (или .env) — тот же, что у бота.

Основной путь: photos.getMessagesUploadServer без peer_id → загрузка файла →
photos.saveMessagesPhoto. ВК сохраняет фото за сообществом (owner_id = -ID сообщества),
и оно подходит для прикрепления к сообщениям сообщества; диалог с пользователем
для этого не нужен.

Запасной путь: если загрузка без peer_id не удалась, пробуем загрузить фото
в личный диалог администратора (WCOIN_UPLOAD_PEER_ID или первый ID из ADMIN_IDS) —
для этого админ должен сначала сам написать сообществу.

Для каждого файла assets/<ключ>.jpg в assets/vk_photos.json пишется строка вида
"profile": "photo-244623378_457239017".

Ключи этапов: profile, bet, side, spin1, spin2, heads, tails, edge, transfer.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

from bot import BASE_DIR, ConfigError, load_config
from vk_client import VkClient

PHOTO_KEYS = (
    'profile', 'bet', 'side', 'spin1', 'spin2',
    'heads', 'tails', 'edge', 'transfer',
)


def photos_path(base: Path) -> Path:
    return base / 'assets' / 'vk_photos.json'


def load_existing(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if v}
    except (OSError, ValueError):
        pass
    return {}


def save_existing(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def find_asset(assets: Path, key: str) -> Optional[Path]:
    for ext in ('.jpg', '.jpeg', '.png'):
        candidate = assets / f'{key}{ext}'
        if candidate.is_file():
            return candidate
    return None


def resolve_peer_id(config) -> Optional[int]:
    """peer_id диалога админа для запасного пути загрузки (может быть None)."""
    raw = os.environ.get('WCOIN_UPLOAD_PEER_ID') or ''
    if raw.strip().isdigit() and int(raw) > 0:
        return int(raw)
    if config.admin_ids:
        return int(config.admin_ids[0])
    return None


def upload_all(vk: VkClient, base: Path, peer_id: Optional[int] = None,
               only: tuple[str, ...] = ()) -> dict[str, str]:
    """Загружает assets/<ключ>.jpg в ВК; возвращает обновлённое соответствие ключ→attachment."""
    path = photos_path(base)
    result = load_existing(path)
    assets = base / 'assets'
    keys = only or PHOTO_KEYS
    for key in keys:
        file_path = find_asset(assets, key)
        if file_path is None:
            print(f'[пропуск] нет файла assets/{key}.jpg')
            continue
        attachment = None
        for attempt in range(2):
            attachment = vk.upload_message_photo(None, str(file_path))
            if attachment:
                break
            if attempt == 0:
                time.sleep(1.5)  # ВК иногда отвечает «invalid access_token» при частых запросах
        if not attachment and peer_id:
            attachment = vk.upload_message_photo(peer_id, str(file_path))
        if attachment:
            result[key] = attachment
            print(f'[ок] {key}: {attachment}')
        else:
            print(f'[ошибка] {key}: не удалось загрузить')
        save_existing(path, result)
        time.sleep(0.4)
    return result


def main() -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f'Ошибка конфигурации: {exc}', file=sys.stderr)
        return 1
    peer_id = resolve_peer_id(config)
    vk = VkClient(config.token, api_version=config.api_version)
    result = upload_all(vk, BASE_DIR, peer_id=peer_id)
    uploaded = sum(1 for k in PHOTO_KEYS if result.get(k))
    print(f'Сохранено: {photos_path(BASE_DIR)} (загружено {uploaded} из {len(PHOTO_KEYS)})')
    return 0 if uploaded >= len(PHOTO_KEYS) else 1


if __name__ == '__main__':
    sys.exit(main())
