import asyncio
import hashlib
import json
import os
import re
import stat
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, TypeGuard, cast
from urllib.parse import unquote
from uuid import uuid4

import httpx
from PIL import Image

from nanobot.bus.events import OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.channels.base import BaseChannel
from nanobot.channels.zulip.config import ZulipConfig
from nanobot.channels.zulip.dispatch import dispatch_text
from nanobot.config.paths import get_media_dir

_MAX_REFS = 1024
_MAX_PNG_BYTES = 8 * 1024 * 1024
_UPLOAD_PATH = re.compile(r"/user_uploads/(?:[a-zA-Z0-9_-]+/)+nanobot\.png")
_ATTACHMENT = re.compile(r"!?\[[^\]\n]*\]\((/user_uploads/[^\s)]+)\)")
_PNG_PATH = re.compile(r"/user_uploads/[0-9]+/(?:[a-zA-Z0-9_-]+/)+[a-zA-Z0-9_.%~-]+\.png", re.I)
_TEMPORARY_PATH = re.compile(r"/user_uploads/temporary/[0-9a-fA-F]+(?:/[a-zA-Z0-9_.%~-]+\.png)?", re.I)


def _json_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


class ZulipError(Exception):
    """A sanitized Zulip failure."""


def _verify_png(data: bytes) -> None:
    try:
        with Image.open(BytesIO(data), formats=("PNG",)) as image:
            if image.width * image.height > 16_000_000:
                raise ZulipError("Zulip PNG exceeds 16 megapixels")
            image.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ZulipError("Zulip PNG is invalid") from None


def _read_png(path: str) -> bytes:
    root = get_media_dir().resolve() / "generated"
    try:
        resolved = Path(path).resolve(strict=True)
        if not resolved.is_relative_to(root) or resolved.suffix.lower() != ".png":
            raise ZulipError("Zulip attachments must be generated PNG files")
        fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_PNG_BYTES:
                raise ZulipError("Zulip PNG exceeds 8 MiB or is not a regular file")
            data = stream.read(_MAX_PNG_BYTES + 1)
        if len(data) > _MAX_PNG_BYTES:
            raise ZulipError("Zulip PNG exceeds 8 MiB")
        _verify_png(data)
        return data
    except (OSError, RuntimeError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ZulipError("Zulip PNG is invalid or unavailable") from None


class QueueExpiredError(ZulipError):
    pass


class ZulipUnauthorizedError(ZulipError):
    pass


@dataclass(frozen=True, slots=True)
class ReplyRoute:
    message_id: int
    topic: str
    chat_id: str


class ZulipChannel(BaseChannel):
    name = "zulip"
    display_name = "Zulip"
    config: ZulipConfig

    def __init__(self, config: Any, bus: MessageBus):
        super().__init__(ZulipConfig.model_validate(config), bus)
        self._topics = {subject: binding for binding, subject in self.config.topic_bindings.items()}
        self._client: httpx.AsyncClient | None = None
        self._task: asyncio.Task[None] | None = None
        self._dispatch_task: asyncio.Task[None] | None = None
        self._bot_id = 0
        self._max_message_length = 0
        self._pending: OrderedDict[str, ReplyRoute] = OrderedDict()
        self._seen: OrderedDict[int, None] = OrderedDict()

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return ZulipConfig().model_dump(by_alias=True, mode="json")

    def _new_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=f"{self.config.site}/api/v1/",
            auth=(self.config.bot_email, self.config.api_key.get_secret_value()),
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            trust_env=False,
        )

    async def _api(self, method: str, path: str, **kwargs: Any) -> dict[str, object]:
        if self._client is None:
            raise ZulipError("Zulip channel is stopped")
        try:
            response = await self._client.request(method, path, **kwargs)
            if response.status_code in {401, 403}:
                raise ZulipUnauthorizedError(f"Zulip denied {method} (HTTP {response.status_code})")
            body: object = response.json()
        except (httpx.HTTPError, ValueError):
            raise ZulipError("Zulip request or response failed") from None
        if _json_object(body):
            if body.get("code") == "BAD_EVENT_QUEUE_ID":
                raise QueueExpiredError("Zulip event queue expired")
            if response.is_success and body.get("result") == "success":
                return body
        raise ZulipError(f"Zulip rejected {method} (HTTP {response.status_code})")

    async def _check_audience(self) -> None:
        stream_id = self.config.stream_id
        details = await self._api("GET", f"streams/{stream_id}")
        stream = details.get("stream")
        if (
            not _json_object(stream)
            or stream.get("stream_id") != stream_id
            or stream.get("invite_only") is not True
            or stream.get("is_web_public") is not False
            or stream.get("history_public_to_subscribers") is not False
            or stream.get("is_archived", False) is not False
        ):
            raise ZulipError("Zulip stream must be active, private and have protected history")
        raw_members = (await self._api("GET", f"streams/{stream_id}/members")).get("subscribers")
        members = cast(list[object], raw_members) if isinstance(raw_members, list) else []
        if (
            len(members) != 2
            or any(type(member) is not int for member in members)
            or set(members) != {self._bot_id, int(self.config.allow_from[0])}
        ):
            raise ZulipError("Zulip stream must have exactly the bot and operator as subscribers")

    async def _verify_installation(self) -> None:
        profile = await self._api("GET", "users/me")
        bot_id = profile.get("user_id")
        owner = int(self.config.allow_from[0])
        if (
            profile.get("is_bot") is not True or profile.get("bot_type") != 1
            or profile.get("bot_owner_id") != owner
            or type(bot_id) is not int or not 0 < bot_id < 2**63 or bot_id == owner
        ):
            raise ZulipError("Use a Generic Bot owned by the configured operator")
        raw_subscriptions = (await self._api("GET", "users/me/subscriptions")).get("subscriptions")
        subscriptions = cast(list[object], raw_subscriptions) if isinstance(raw_subscriptions, list) else []
        if (
            len(subscriptions) != 1 or not _json_object(subscription := subscriptions[0])
            or subscription.get("stream_id") != self.config.stream_id
        ):
            raise ZulipError("The dedicated bot must subscribe only to the configured stream")
        self._bot_id = bot_id
        await self._check_audience()

    async def verify_setup(self) -> None:
        """Check a disabled channel's live Zulip setup without registering a queue."""
        self.config.validate_pilot()
        async with self._new_client() as client:
            self._client = client
            try:
                await self._verify_installation()
                response = await self._api("GET", f"users/me/{self.config.stream_id}/topics")
                raw_topics = response.get("topics")
                topics = cast(list[object], raw_topics) if isinstance(raw_topics, list) else []
                names = {topic.get("name") for topic in topics if _json_object(topic) and isinstance(topic.get("name"), str)}
                if not self._topics.keys() <= names:
                    raise ZulipError("Create the configured topics and check their exact spelling")
            finally:
                self._client = None

    async def start(self) -> None:
        self.config.validate_pilot()
        self._task = asyncio.current_task()
        queue_id: str | None = None
        cursor = -1
        try:
            async with self._new_client() as client:
                self._client = client
                try:
                    await self._verify_installation()
                    retry_delay = 2
                    while True:
                        try:
                            if queue_id is None:
                                registered = await self._api("POST", "register", data={
                                    "event_types": json.dumps(["message"]),
                                    "apply_markdown": "false",
                                })
                                registered_id = registered.get("queue_id")
                                registered_cursor = registered.get("last_event_id")
                                limit = registered.get("max_message_length")
                                if not isinstance(registered_id, str) or not registered_id or type(registered_cursor) is not int:
                                    raise ZulipError("Zulip returned an invalid queue registration")
                                queue_id, cursor = registered_id, registered_cursor
                                self._max_message_length = limit if type(limit) is int and limit > 0 else 10000
                                self._running = True
                                self.logger.info("Zulip event queue ready")
                            batch = await self._api("GET", "events", params={
                                "queue_id": queue_id, "last_event_id": cursor,
                            }, timeout=httpx.Timeout(120, connect=5))
                            events = batch.get("events")
                            if not isinstance(events, list):
                                raise ZulipError("Zulip returned an invalid event batch")
                            retry_delay = 2
                            for event in cast(list[object], events):
                                if not _json_object(event):
                                    continue
                                event_id = event.get("id")
                                if type(event_id) is not int or event_id <= cursor:
                                    continue
                                if event.get("type") == "message":
                                    try:
                                        await self._receive(event.get("message"))
                                    except ZulipUnauthorizedError:
                                        raise
                                    except ZulipError as exc:
                                        self.logger.warning("Zulip input withheld: {}", exc)
                                cursor = event_id
                        except ZulipUnauthorizedError:
                            raise
                        except QueueExpiredError:
                            queue_id = None
                            self._running = False
                            self.logger.warning("Zulip queue expired; registering again without replay")
                        except ZulipError as exc:
                            self.logger.warning("Zulip queue unavailable: {}", exc)
                            await asyncio.sleep(retry_delay)
                            retry_delay = min(retry_delay * 2, 60)
                finally:
                    self._running = False
                    if self._dispatch_task is not None:
                        self._dispatch_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await self._dispatch_task
                        self._dispatch_task = None
                    self._pending.clear()
                    if isinstance(queue_id, str) and queue_id:
                        with suppress(ZulipError):
                            await self._api("DELETE", "events", params={"queue_id": queue_id}, timeout=2)
        finally:
            self._client = None
            self._task = None

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task

    async def _download_png(self, path: str) -> bytes:
        if not _PNG_PATH.fullmatch(path) or any(c in unquote(path.rsplit("/", 1)[-1]) for c in "/\\"):
            raise ZulipError("請上傳一張 Zulip PNG 附件")
        if self._client is None:
            raise ZulipError("Zulip channel is stopped")
        try:
            async with asyncio.timeout(15):
                temporary = (await self._api("GET", path.removeprefix("/"))).get("url")
                if (
                    not isinstance(temporary, str) or not _TEMPORARY_PATH.fullmatch(temporary)
                    or any(c in unquote(temporary.rsplit("/", 1)[-1]) for c in "/\\")
                ):
                    raise ZulipError("Zulip returned an invalid temporary attachment URL")
                async with self._client.stream(
                    "GET", self.config.site + temporary, auth=None, headers={"Accept-Encoding": "identity"},
                ) as response:
                    if (
                        response.status_code != 200
                        or response.headers.get("content-type", "").partition(";")[0] != "image/png"
                        or response.headers.get("content-encoding", "identity") != "identity"
                    ):
                        raise ZulipError("Zulip PNG download was rejected")
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(data) + len(chunk) > _MAX_PNG_BYTES:
                            raise ZulipError("Zulip PNG exceeds 8 MiB")
                        data.extend(chunk)
            result = bytes(data)
            await asyncio.to_thread(_verify_png, result)
            return result
        except (httpx.HTTPError, TimeoutError):
            raise ZulipError("Zulip PNG download failed") from None

    async def _receive(self, message: object) -> None:
        if not _json_object(message) or message.get("type") != "stream":
            return
        sender = message.get("sender_id")
        stream_id = message.get("stream_id")
        message_id = message.get("id")
        topic = message.get("subject")
        content = message.get("content")
        if (
            type(sender) is not int or str(sender) != self.config.allow_from[0]
            or type(stream_id) is not int or stream_id != self.config.stream_id
            or type(message_id) is not int or message_id <= 0 or message_id in self._seen
            or not isinstance(topic, str) or topic not in self._topics
            or not isinstance(content, str) or not content.strip()
            or message.get("content_type") != "text/x-markdown"
        ):
            return
        await self._check_audience()
        realm = hashlib.sha256(self.config.site.encode()).hexdigest()
        chat_id = f"v1:{realm}:{self._bot_id}:user:{sender}:stream:{stream_id}:topic:{self._topics[topic]}"
        ref = uuid4().hex
        route = ReplyRoute(message_id, topic, chat_id)
        self._pending[ref] = route
        self._seen[message_id] = None
        if len(self._pending) > _MAX_REFS:
            self._pending.popitem(last=False)
        if len(self._seen) > _MAX_REFS:
            self._seen.popitem(last=False)
        metadata = {"message_id": str(message_id), "zulip_reply_ref": ref}
        command, _, prompt = content.partition(" ")
        binding = {
            "/claude": self.config.claude_topic_binding,
            "/codex": self.config.codex_topic_binding,
            "/devin": self.config.devin_topic_binding,
            "/kirocrew": self.config.kirocrew_topic_binding,
            "/omp": self.config.omp_topic_binding,
        }.get(command)
        if binding:
            agent = command[1:]
            reply = OutboundMessage(self.name, chat_id, "", metadata={**metadata, "latency_ms": 0})
            prompt = prompt.strip()
            if self._topics[topic] != binding:
                reply.content = f"這個 Topic 未啟用 {command} 派工。"
            elif not prompt or len(prompt) > 2000 or _ATTACHMENT.search(prompt):
                reply.content = f"請用 {command} 加上 1 至 2000 字的純文字任務。"
            elif self._dispatch_task is not None and not self._dispatch_task.done():
                reply.content = "正在處理上一筆派工，請等原 Topic 回覆後再送。"
            else:
                self._dispatch_task = asyncio.create_task(self._dispatch(route, reply, ref, content, agent, prompt))
                return
            await self.send(reply)
            return
        media: list[str] = []
        admitted = False
        try:
            paths = list(dict.fromkeys(_ATTACHMENT.findall(content)))
            if paths:
                try:
                    if len(paths) != 1:
                        raise ZulipError("每次只支援一張 Zulip PNG 附件")
                    source = await self._check_reply_route(route)
                    if source.get("content") != content:
                        raise ZulipError("Zulip source attachment message changed")
                    data = await self._download_png(paths[0])
                    if (await self._check_reply_route(route)).get("content") != content:
                        raise ZulipError("Zulip source attachment message changed")
                    with NamedTemporaryFile(dir=get_media_dir(self.name), suffix=".png", delete=False) as image:
                        media.append(image.name)
                        image.write(data)
                    content = _ATTACHMENT.sub("", content).strip() or "請描述這張圖片。"
                except (OSError, ZulipError) as exc:
                    self.logger.warning("Zulip PNG input withheld: {}", exc if isinstance(exc, ZulipError) else "storage failed")
                    await self.send(OutboundMessage(
                        channel=self.name, chat_id=chat_id,
                        content="無法讀取圖片。請上傳一張不超過 8 MiB、1600 萬像素的 PNG。",
                        metadata={**metadata, "latency_ms": 0},
                    ))
                    return
            admitted = await self._handle_message(
                sender_id=str(sender), chat_id=chat_id, content=content,
                session_key=f"{self.name}:{chat_id}",
                media=media, metadata=metadata,
            )
        finally:
            if not admitted:
                self._pending.pop(ref, None)
                for path in media:
                    with suppress(OSError):
                        Path(path).unlink()

    async def _dispatch(
        self, route: ReplyRoute, reply: OutboundMessage, ref: str, content: str, agent: str, prompt: str,
    ) -> None:
        try:
            if (await self._check_reply_route(route)).get("content") != content:
                raise ZulipError("Dispatch source message changed")
        except ZulipError:
            self.logger.warning("Zulip {} dispatch withheld for message {}", agent, route.message_id)
            self._pending.pop(ref, None)
            return
        try:
            reply.content = await dispatch_text(agent, prompt)
        except (OSError, ValueError, AttributeError, KeyError, TypeError) as exc:
            self.logger.warning("Zulip {} dispatch failed for message {}: {}", agent, route.message_id, type(exc).__name__)
            reply.content = f"/{agent} 派工未取得有效回執。請查看本機日誌確認狀態後再送。"
        await self.send(reply)

    async def _check_reply_route(self, route: ReplyRoute) -> dict[str, object]:
        source = (await self._api("GET", f"messages/{route.message_id}", params={
            "apply_markdown": "false", "allow_empty_topic_name": "true",
        })).get("message")
        if (
            not _json_object(source) or source.get("type") != "stream"
            or source.get("id") != route.message_id
            or source.get("stream_id") != self.config.stream_id
            or source.get("subject") != route.topic
            or source.get("sender_id") != int(self.config.allow_from[0])
        ):
            raise ZulipError("Zulip source message no longer matches its original route")
        await self._check_audience()
        return source

    async def send(self, msg: OutboundMessage) -> None:
        ref = msg.metadata.get("zulip_reply_ref")
        # Deliver completed turns and explicit media replies to the admitted input.
        if msg.event is not None or not isinstance(ref, str):
            return
        if not msg.media and (
            not msg.content.strip() or type(msg.metadata.get("latency_ms")) is not int
        ):
            return
        route = self._pending.get(ref)
        if route is None or msg.channel != self.name or msg.chat_id != route.chat_id:
            return
        self._pending.pop(ref)
        try:
            if msg.buttons or len(msg.media) > 1:
                raise ZulipError("Zulip replies support text and one PNG attachment")
            content = msg.content
            if len(content) > self._max_message_length:
                raise ZulipError("Zulip response exceeds the server's message limit")
            await self._check_reply_route(route)
            if msg.media:
                data = await asyncio.to_thread(_read_png, msg.media[0])
                uploaded = await self._api("POST", "user_uploads", files={
                    "file": ("nanobot.png", data, "image/png"),
                })
                url = uploaded.get("url") or uploaded.get("uri")
                if not isinstance(url, str) or not _UPLOAD_PATH.fullmatch(url):
                    raise ZulipError("Zulip returned an invalid PNG attachment URL")
                content = f"{content.rstrip()}\n\n[PNG]({url})".lstrip()
                if len(content) > self._max_message_length:
                    raise ZulipError("Zulip response exceeds the server's message limit")
                await self._check_reply_route(route)
            await self._api("POST", "messages", data={
                "type": "stream", "to": self.config.stream_id, "topic": route.topic, "content": content,
            })
        except ZulipError as exc:
            self.logger.warning("Zulip reply not confirmed and will not be retried: {}", exc)
