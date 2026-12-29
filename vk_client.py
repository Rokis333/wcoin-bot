# -*- coding: utf-8 -*-
"""Минимальный клиент VK API для Bots Long Poll и сообщений сообщества."""

from __future__ import annotations

import json
import logging
import os
import random
import time
from typing import Any, Iterable, Optional

import requests

logger = logging.getLogger(__name__)

# Рабочие адреса API: основной и запасной (на случай недоступности одного из них).
DEFAULT_ENDPOINTS = ('https://api.vk.com/method/', 'https://api.vk.ru/method/')

# Коды ошибок VK, при которых имеет смысл повторить запрос:
# 6 — слишком много запросов в секунду, 9 — слишком частое обращение, 10 — внутренняя ошибка.
RETRYABLE_API_CODES = {6, 9, 10}


class VkApiError(Exception):
    """Ошибка, вернувшаяся в поле error ответа VK API."""

    def __init__(self, method: str, error: dict):
        self.method = method
        self.error = error or {}
        self.code = self.error.get('error_code')
        self.message = str(self.error.get('error_msg') or 'unknown error')
        super().__init__(f'VK API {method}: ошибка {self.code}: {self.message}')


class VkClient:
    def __init__(
        self,
        token: str,
        api_version: str = '5.199',
        endpoint: Optional[str] = None,
        session: Optional[requests.Session] = None,
        timeout: float = 15.0,
        sleep=time.sleep,
    ):
        if not token:
            raise ValueError('Не задан ключ доступа VK')
        self.token = token
        self.api_version = api_version
        self.timeout = float(timeout)
        self._sleep = sleep
        self._session = session or requests.Session()
        self._session.headers.setdefault('User-Agent', 'WCoinBot/1.0')
        self._endpoints = [endpoint] if endpoint else list(DEFAULT_ENDPOINTS)
        self._endpoint_index = 0

    @property
    def endpoint(self) -> str:
        return self._endpoints[self._endpoint_index]

    # --- низкоуровневые запросы ---

    def call(self, method: str, params: Optional[dict] = None, timeout: Optional[float] = None,
             retries: int = 1) -> Any:
        """Вызывает метод API ВКонтакте и возвращает поле response."""
        data = dict(params or {})
        data['v'] = self.api_version
        headers = {'Authorization': f'Bearer {self.token}'}
        last_error: Optional[Exception] = None
        attempts = retries + 1
        for attempt in range(attempts):
            url = self.endpoint + method
            try:
                response = self._session.post(
                    url, data=data, timeout=timeout or self.timeout, headers=headers
                )
                response.raise_for_status()
                payload = response.json()
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                # Если основной адрес не отвечает, пробуем запасной.
                if len(self._endpoints) > 1 and attempt == 0:
                    self._endpoint_index = (self._endpoint_index + 1) % len(self._endpoints)
                    logger.warning('Адрес %s недоступен (%s), пробую %s', url, exc, self.endpoint)
                if attempt + 1 < attempts:
                    self._sleep(0.5)
                continue
            if not isinstance(payload, dict):
                last_error = ValueError(f'VK API {method}: неожиданный ответ {payload!r}')
                if attempt + 1 < attempts:
                    self._sleep(0.5)
                continue
            error = payload.get('error')
            if error:
                api_error = VkApiError(method, error)
                if api_error.code in RETRYABLE_API_CODES and attempt + 1 < attempts:
                    logger.warning('VK API %s вернул временную ошибку %s — повторяю', method, api_error.code)
                    self._sleep(1.0)
                    continue
                raise api_error
            return payload.get('response')
        if last_error is not None:
            raise last_error
        raise RuntimeError(f'VK API {method}: неизвестная ошибка')

    # --- Bots Long Poll ---

    def get_long_poll_server(self, group_id: int) -> tuple[str, str, str]:
        """Возвращает (server, key, ts) для Bots Long Poll."""
        response = self.call('groups.getLongPollServer', {'group_id': int(group_id)}, timeout=15)
        try:
            return str(response['server']), str(response['key']), str(response['ts'])
        except (TypeError, KeyError) as exc:
            raise VkApiError(
                'groups.getLongPollServer',
                {'error_code': None, 'error_msg': f'неожиданный ответ: {response!r}'},
            ) from exc

    def poll_long_poll(self, server: str, key: str, ts: str, wait: int = 25) -> dict:
        """Один запрос к Long Poll серверу. Возвращает разобранный JSON."""
        params = {'act': 'a_check', 'key': key, 'ts': ts, 'wait': int(wait)}
        # Токен на сервер Long Poll не отправляем: заголовка Authorization здесь нет.
        response = self._session.get(server, params=params, timeout=int(wait) + 15)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError(f'Long Poll вернул неожиданный ответ: {data!r}')
        return data

    # --- сообщения ---

    def send_message(self, peer_id: int, message: str, keyboard: Optional[str] = None,
                     attachment: Optional[str] = None) -> Any:
        params: dict[str, Any] = {
            'message': message,
            'random_id': random.randint(1, 2_147_483_647),
        }
        # Для беседы шлём через peer_ids: тогда ВК возвращает conversation_message_id
        # (с peer_id для сообщества в беседе приходит 0, а история не хранится).
        if int(peer_id) >= 2_000_000_000:
            params['peer_ids'] = str(int(peer_id))
        else:
            params['peer_id'] = int(peer_id)
        if keyboard is not None:
            params['keyboard'] = (
                keyboard if isinstance(keyboard, str) else json.dumps(keyboard, ensure_ascii=False)
            )
        if attachment:
            params['attachment'] = attachment
        return self.call('messages.send', params)

    def edit_message(self, peer_id: int, message_id: int, message: str,
                     keyboard: Optional[str] = None, attachment: Optional[str] = None) -> Any:
        params: dict[str, Any] = {
            'peer_id': int(peer_id),
            'message': message,
        }
        # В беседе сообщества правят по conversation_message_id (cmid), в ЛС — по message_id.
        if int(peer_id) >= 2_000_000_000:
            params['cmid'] = int(message_id)
        else:
            params['message_id'] = int(message_id)
        if keyboard is not None:
            params['keyboard'] = (
                keyboard if isinstance(keyboard, str) else json.dumps(keyboard, ensure_ascii=False)
            )
        if attachment:
            params['attachment'] = attachment
        return self.call('messages.edit', params)

    def delete_message(self, peer_id: int, message_id: int) -> Any:
        """Удаляет сообщение бота: в беседе — по cmids, в ЛС — по message_ids."""
        if int(peer_id) >= 2_000_000_000:
            params = {'peer_id': int(peer_id), 'cmids': str(int(message_id)),
                      'delete_for_all': 1}
        else:
            params = {'message_ids': str(int(message_id)), 'delete_for_all': 1}
        return self.call('messages.delete', params)

    def send_message_event_answer(self, event_id: str, user_id: int, peer_id: int,
                                  event_data: dict | str | None = None) -> Any:
        params = {
            'event_id': str(event_id),
            'user_id': int(user_id),
            'peer_id': int(peer_id),
        }
        if event_data is not None:
            params['event_data'] = (
                event_data if isinstance(event_data, str)
                else json.dumps(event_data, ensure_ascii=False)
            )
        return self.call('messages.sendMessageEventAnswer', params)

    # --- пользователи и сообщество ---

    def get_user_first_name(self, user_id: int) -> str:
        response = self.call('users.get', {'user_ids': str(int(user_id)), 'lang': 'ru'})
        if isinstance(response, list) and response:
            user = response[0] or {}
            return str(user.get('first_name') or '').strip()
        return ''

    def get_first_names(self, user_ids: Iterable[int]) -> dict[int, str]:
        ids = [int(u) for u in user_ids]
        if not ids:
            return {}
        response = self.call(
            'users.get', {'user_ids': ','.join(str(u) for u in ids), 'lang': 'ru'}
        )
        result: dict[int, str] = {}
        if isinstance(response, list):
            for item in response:
                if not isinstance(item, dict):
                    continue
                try:
                    result[int(item.get('id'))] = str(item.get('first_name') or '').strip()
                except (TypeError, ValueError):
                    continue
        return result

    def get_conversation_members(self, peer_id: int, count: int = 200) -> tuple[list[int], dict[int, str]]:
        """Участники беседы: (список user_id, словарь id→имя из профилей)."""
        response = self.call(
            'messages.getConversationMembers',
            {'peer_id': int(peer_id), 'count': int(count), 'fields': 'first_name'},
        )
        ids: list[int] = []
        profiles: dict[int, str] = {}
        if isinstance(response, dict):
            for item in response.get('items') or []:
                try:
                    mid = int(item.get('member_id') or 0)
                except (AttributeError, TypeError, ValueError):
                    continue
                if mid > 0:
                    ids.append(mid)
            for prof in response.get('profiles') or []:
                if not isinstance(prof, dict):
                    continue
                try:
                    profiles[int(prof.get('id'))] = str(prof.get('first_name') or '').strip()
                except (TypeError, ValueError):
                    continue
        return ids, profiles

    def get_conversation_roles(self, peer_id: int, limit: int = 1000) -> dict[int, str]:
        """Роли участников беседы: {user_id: 'owner' | 'admin' | 'member'}.

        Сообщества-участники (отрицательные member_id) пропускаются.
        """
        roles: dict[int, str] = {}
        offset = 0
        while offset < limit:
            response = self.call(
                'messages.getConversationMembers',
                {'peer_id': int(peer_id), 'count': 200, 'offset': offset},
            )
            if not isinstance(response, dict):
                break
            items = response.get('items') or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    mid = int(item.get('member_id') or 0)
                except (TypeError, ValueError):
                    continue
                if mid <= 0:
                    continue
                if item.get('is_owner'):
                    roles[mid] = 'owner'
                elif item.get('is_admin'):
                    roles[mid] = 'admin'
                else:
                    roles[mid] = 'member'
            try:
                total = int(response.get('count') or 0)
            except (TypeError, ValueError):
                total = 0
            offset += len(items)
            if not items or offset >= total:
                break
        return roles

    def resolve_screen_name(self, screen_name: str) -> Optional[int]:
        """ID пользователя ВК по короткому имени (@ник, vk.com/ник); None — если не найден."""
        name = str(screen_name or '').strip().lstrip('@')
        if not name:
            return None
        response = self.call('utils.resolveScreenName', {'screen_name': name})
        if isinstance(response, dict) and response.get('type') == 'user':
            try:
                uid = int(response.get('object_id') or 0)
            except (TypeError, ValueError):
                return None
            return uid if uid > 0 else None
        return None

    def get_group(self, group_id: int) -> dict:
        response = self.call('groups.getById', {'group_id': int(group_id)})
        if isinstance(response, dict):
            if isinstance(response.get('groups'), list) and response['groups']:
                return response['groups'][0] or {}
            return response
        if isinstance(response, list) and response:
            return response[0] or {}
        return {}

    def get_long_poll_settings(self, group_id: int) -> dict:
        response = self.call('groups.getLongPollSettings', {'group_id': int(group_id)})
        return response if isinstance(response, dict) else {}

    def set_long_poll_settings(self, group_id: int, settings: dict) -> Any:
        params = {'group_id': int(group_id)}
        params.update(settings)
        return self.call('groups.setLongPollSettings', params)

    # --- загрузка фотографий в сообщения ---

    def upload_message_photo(self, peer_id: Optional[int], file_path: str) -> Optional[str]:
        """Загружает фото и возвращает attachment вида photo<owner>_<id> или None.

        Если peer_id не задан, загрузка идёт от имени сообщества без привязки к диалогу:
        фото сохраняется за сообществом и прикрепляется к его сообщениям.
        """
        try:
            params: dict[str, Any] = {} if peer_id is None else {'peer_id': int(peer_id)}
            upload = self.call('photos.getMessagesUploadServer', params)
            url = upload.get('upload_url') if isinstance(upload, dict) else None
            if not url:
                return None
            with open(file_path, 'rb') as fh:
                files = {'photo': (os.path.basename(file_path), fh, 'image/jpeg')}
                resp = self._session.post(url, files=files, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            photo = data.get('photo')
            if not photo:
                return None
            saved = self.call(
                'photos.saveMessagesPhoto',
                {'photo': photo, 'server': data.get('server'), 'hash': data.get('hash')},
            )
            if isinstance(saved, list) and saved:
                p = saved[0]
                return f"photo{int(p['owner_id'])}_{int(p['id'])}"
        except Exception as exc:  # noqa: BLE001 — загрузка фото не должна ронять бота
            logger.warning('Не удалось загрузить фото %s: %s', file_path, exc)
        return None
