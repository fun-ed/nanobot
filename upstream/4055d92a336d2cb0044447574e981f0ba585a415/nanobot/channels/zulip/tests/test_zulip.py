import asyncio
import os
from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import pytest

from nanobot.bus.events import OutboundMessage
from nanobot.bus.outbound_events import ProgressEvent
from nanobot.bus.queue import MessageBus
from nanobot.channels.contracts import ChannelValidationContext
from nanobot.channels.zulip.config import validate_setup
from nanobot.channels.zulip.runtime import ZulipChannel, ZulipError

CONFIG = {
    "enabled": True,
    "site": "https://example.zulipchat.com",
    "botEmail": "test-bot@example.zulipchat.com",
    "apiKey": "synthetic-test-key",
    "streamId": 7,
    "topicBindings": {"daily": "Daily", "lab": "Lab"},
    "allowFrom": ["11"],
}


def message(message_id=51, **changes):
    return {
        "type": "stream", "stream_id": 7, "sender_id": 11, "id": message_id,
        "subject": "Daily", "content": "Hello", "content_type": "text/x-markdown", **changes,
    }


class ZulipFixture:
    def __init__(self):
        self.members = [11, 90]
        self.bot_type = 1
        self.bot_owner = None
        self.subscriptions = [{"stream_id": 7}]
        self.topics = [{"name": "Daily"}, {"name": "Lab"}]
        self.register_status = 200
        self.stream = {"stream_id": 7, "invite_only": True, "is_web_public": False,
                       "history_public_to_subscribers": False}
        self.messages = {}
        self.events = asyncio.Queue()
        self.registrations = 0
        self.deleted = []
        self.sent = []
        self.uploads = []
        self.after_upload = lambda: None
        self.downloads = []
        self.png = b""
        self.temporary_path = "/user_uploads/temporary/abc123/picture.png"
        self.timeout_on_send = False

    async def request(self, request):
        path = request.url.path.removeprefix("/api/v1/")
        if path == "users/me":
            payload = {"user_id": 90, "is_bot": True, "bot_type": self.bot_type,
                       "bot_owner_id": self.members[0] if self.bot_owner is None else self.bot_owner}
        elif path == "users/me/subscriptions":
            payload = {"subscriptions": self.subscriptions}
        elif path == "users/me/7/topics":
            payload = {"topics": self.topics}
        elif path == "streams/7":
            payload = {"stream": self.stream}
        elif path == "streams/7/members":
            payload = {"subscribers": self.members}
        elif path == "register":
            self.registrations += 1
            assert b"client_capabilities" not in request.content
            if self.register_status != 200:
                return httpx.Response(self.register_status, json={"result": "error"})
            payload = {"queue_id": f"queue-{self.registrations}", "last_event_id": -1, "max_message_length": 10000}
        elif path == "events" and request.method == "DELETE":
            self.deleted.append(request.url.params["queue_id"])
            payload = {}
        elif path == "events":
            events = await self.events.get()
            if events is None:
                return httpx.Response(400, json={"result": "error", "code": "BAD_EVENT_QUEUE_ID"})
            payload = {"events": events}
        elif path.startswith("messages/"):
            payload = {"message": self.messages.get(int(path.split("/")[-1]))}
        elif path.startswith("user_uploads/1/"):
            self.downloads.append("authorize")
            payload = {"url": self.temporary_path}
        elif request.url.path == self.temporary_path:
            assert "authorization" not in request.headers
            self.downloads.append("download")
            return httpx.Response(200, content=self.png, headers={"Content-Type": "image/png"})
        elif path == "user_uploads" and request.method == "POST":
            self.uploads.append(request.content)
            self.after_upload()
            payload = {"url": "/user_uploads/1/abc/nanobot.png"}
        elif path == "messages" and request.method == "POST":
            self.sent.append(parse_qs(request.content.decode()))
            if self.timeout_on_send:
                raise httpx.ReadTimeout("synthetic timeout")
            payload = {"id": 456}
        else:
            raise AssertionError(request.url)
        return httpx.Response(200, json={"result": "success", **payload})

    def attach(self, channel, monkeypatch):
        monkeypatch.setattr(channel, "_new_client", lambda: httpx.AsyncClient(
            base_url=f"{CONFIG['site']}/api/v1/", transport=httpx.MockTransport(self.request),
        ))

    async def publish(self, *messages):
        self.messages.update((item["id"], item) for item in messages)
        await self.events.put([{"id": item["id"], "type": "message", "message": item} for item in messages])


async def next_input(channel):
    return await asyncio.wait_for(channel.bus.consume_inbound(), 2)


def answer(msg, content="An answer"):
    return OutboundMessage(msg.channel, msg.chat_id, content, metadata={**msg.metadata, "latency_ms": 10})


@pytest.fixture
async def running_channel(monkeypatch):
    fixture = ZulipFixture()
    channel = ZulipChannel(CONFIG, MessageBus())
    fixture.attach(channel, monkeypatch)
    task = asyncio.create_task(channel.start())
    try:
        yield fixture, channel
    finally:
        await channel.stop()
        await asyncio.gather(task, return_exceptions=True)


async def test_topic_identity_and_original_reply(running_channel):
    fixture, channel = running_channel
    await fixture.publish(message(51), message(52), message(53) | {"subject": "Lab"})
    first, same, other = [await next_input(channel) for _ in range(3)]
    assert first.sender_id == "11"
    assert first.session_key == same.session_key == f"zulip:{first.chat_id}"
    assert first.session_key != other.session_key
    assert first.chat_id != other.chat_id
    assert first.session_key.endswith(":stream:7:topic:daily")
    assert other.session_key.endswith(":stream:7:topic:lab")

    final = answer(first)
    await channel.send(replace(final, chat_id=other.chat_id))
    await channel.send(replace(final, event=ProgressEvent(content="progress")))
    await channel.send(replace(final, metadata={}))
    await channel.send(final)
    await channel.send(final)
    assert fixture.sent == [{"type": ["stream"], "to": ["7"], "topic": ["Daily"], "content": ["An answer"]}]

@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("agent", ["devin", "omp", "codex", "claude", "kirocrew"])
async def test_acp_dispatch_checks_topic_and_reuses_original_route(running_channel, monkeypatch, fails, agent):
    fixture, channel = running_channel
    setattr(channel.config, f"{agent}_topic_binding", "lab")
    calls = []

    async def dispatch(backend, prompt):
        calls.append((backend, prompt))
        if fails:
            raise TimeoutError
        return "Verified ACP receipt"

    monkeypatch.setattr("nanobot.channels.zulip.runtime.dispatch_text", dispatch)
    invalid = message(52, subject="Lab", sender_id=88, content=f"/{agent} unauthorized")
    wrong_topic = message(53, content=f"/{agent} wrong topic")
    valid = message(54, subject="Lab", content=f"/{agent} synthetic task")
    fixture.messages.update((item["id"], item) for item in (invalid, wrong_topic, valid))
    await channel._receive(invalid)
    await channel._receive(wrong_topic)
    assert calls == []
    assert fixture.sent[0]["topic"] == ["Daily"]
    await channel._receive(valid)
    await channel._receive(valid)
    await asyncio.wait_for(channel._dispatch_task, 2)
    assert calls == [(agent, "synthetic task")]
    assert len(fixture.sent) == 2
    assert fixture.sent[1]["topic"] == ["Lab"]
    expected = "未取得有效回執" if fails else "Verified ACP receipt"
    assert expected in fixture.sent[1]["content"][0]


async def test_message_tool_cannot_consume_the_final_reply(running_channel, tmp_path):
    from functools import partial

    from nanobot.agent.tools.context import RequestContext, request_context
    from nanobot.agent.tools.message import MessageTool
    from nanobot.cli.gateway_runtime import _deliver_to_channel
    from nanobot.session.manager import SessionManager

    fixture, channel = running_channel
    await fixture.publish(message())
    incoming = await next_input(channel)
    manager = SessionManager(tmp_path)
    tool = MessageTool(send_callback=partial(_deliver_to_channel, bus=channel.bus, session_manager=manager))
    with request_context(RequestContext(
        incoming.channel, incoming.chat_id, session_key=incoming.session_key,
        session_generation="test-generation", metadata=incoming.metadata,
    )):
        await tool.execute(content="Tool output")
    outgoing = await asyncio.wait_for(channel.bus.consume_outbound(), 2)
    assert "_session_key" not in outgoing.metadata
    await channel.send(outgoing)
    await channel.send(answer(incoming))
    assert [row["content"] for row in fixture.sent] == [["An answer"]]


@pytest.mark.parametrize("case", ["success", "outside", "invalid", "audience_changed"])
async def test_message_tool_png_reply(running_channel, tmp_path, monkeypatch, case):
    from PIL import Image

    from nanobot.agent.tools.context import RequestContext, request_context
    from nanobot.agent.tools.message import MessageTool

    fixture, channel = running_channel
    media = tmp_path / "media"
    generated = media / "generated"
    generated.mkdir(parents=True)
    monkeypatch.setattr("nanobot.channels.zulip.runtime.get_media_dir", lambda: media)
    png = (tmp_path if case == "outside" else generated) / "test.png"
    if case == "invalid":
        png.write_bytes(b"not an image")
    else:
        Image.new("RGB", (1, 1)).save(png)
    if case == "audience_changed":
        fixture.after_upload = lambda: fixture.members.append(12)
    await fixture.publish(message())
    incoming = await next_input(channel)
    tool = MessageTool(send_callback=channel.send)
    with request_context(RequestContext(incoming.channel, incoming.chat_id, metadata=incoming.metadata)):
        await tool.execute(content="Screenshot", media=[str(png)])
        await tool.execute(content="Duplicate", media=[str(png)])
    if case in {"success", "audience_changed"}:
        upload, = fixture.uploads
        assert b'filename="nanobot.png"' in upload
        assert png.read_bytes() in upload
    else:
        assert fixture.uploads == []
    if case == "success":
        reply, = fixture.sent
        assert reply["topic"] == ["Daily"]
        assert reply["to"] == ["7"]
        assert reply["content"] == ["Screenshot\n\n[PNG](/user_uploads/1/abc/nanobot.png)"]
    else:
        assert fixture.sent == []


@pytest.mark.parametrize("case", ["ok", "invalid", "oversize", "unsafe_url", "unauthorized"])
async def test_inbound_png(running_channel, tmp_path, monkeypatch, case):
    from io import BytesIO
    from pathlib import Path

    from PIL import Image

    from nanobot.agent.context import ContextBuilder

    fixture, channel = running_channel
    image = BytesIO()
    Image.new("RGB", (4, 4)).save(image, format="PNG")
    fixture.png = b"invalid" if case == "invalid" else image.getvalue()
    monkeypatch.setattr("nanobot.channels.zulip.runtime.get_media_dir", lambda _channel: tmp_path)
    if case == "oversize":
        monkeypatch.setattr("nanobot.channels.zulip.runtime._MAX_PNG_BYTES", 1)
    if case == "unsafe_url":
        fixture.temporary_path = "https://example.org/fake.png"
    item = message(content="Count the shapes. [picture.png](/user_uploads/1/abc/picture.png)")
    if case == "unauthorized":
        item["sender_id"] = 12
    fixture.messages[51] = item
    await channel._receive(item)
    if case == "ok":
        incoming = await next_input(channel)
        path, = incoming.media
        assert incoming.content == "Count the shapes."
        assert Path(path).read_bytes() == fixture.png
        blocks = ContextBuilder(tmp_path).build_user_content(incoming.content, incoming.media)
        image, = (block for block in blocks if block["type"] == "image_url")
        assert image["image_url"]["url"].startswith("data:image/png;base64,")
        assert fixture.sent == []
    else:
        assert channel.bus.inbound.empty()
        assert not list(tmp_path.glob("*.png"))
        if case != "unauthorized":
            reply, = fixture.sent
            assert reply["topic"] == ["Daily"]
    levels = {"unauthorized": [], "unsafe_url": ["authorize"]}
    assert fixture.downloads == levels.get(case, ["authorize", "download"])


async def test_rejects_unauthorized_and_duplicate_events(running_channel):
    fixture, channel = running_channel
    await fixture.publish(
        message(51, sender_id=12), message(52, sender_id=90), message(53, stream_id=8),
        message(54, subject="daily"), message(55, type="private"), message(56), message(57),
    )
    await fixture.publish(message(56), message(58))
    assert [(await next_input(channel)).metadata["message_id"] for _ in range(3)] == ["56", "57", "58"]
    assert fixture.sent == []
    assert channel.bus.outbound.empty()


@pytest.mark.parametrize("changed", ["topic", "stream", "membership", "visibility", "history"])
async def test_withholds_reply_when_route_or_audience_changes(running_channel, changed):
    fixture, channel = running_channel
    await fixture.publish(message())
    incoming = await next_input(channel)
    if changed == "topic":
        fixture.messages[51]["subject"] = "Lab"
    elif changed == "stream":
        fixture.messages[51]["stream_id"] = 8
    elif changed == "membership":
        fixture.members.append(12)
    elif changed == "visibility":
        fixture.stream["invite_only"] = False
    else:
        fixture.stream["history_public_to_subscribers"] = True
    await channel.send(answer(incoming))
    assert fixture.sent == []


async def test_expired_queue_deduplicates_and_stop_cleans_up(running_channel):
    fixture, channel = running_channel
    await fixture.publish(message(51))
    await next_input(channel)
    await fixture.events.put(None)
    await fixture.publish(message(51), message(52))
    assert (await next_input(channel)).metadata["message_id"] == "52"
    assert fixture.registrations == 2
    await channel.stop()
    assert fixture.deleted == ["queue-2"]
    assert not channel.is_running


async def test_send_timeout_does_not_post_twice(running_channel):
    fixture, channel = running_channel
    fixture.timeout_on_send = True
    await fixture.publish(message())
    outgoing = answer(await next_input(channel))
    await channel.send(outgoing)
    await channel.send(outgoing)
    assert len(fixture.sent) == 1


async def test_unexpected_subscriber_prevents_start(monkeypatch):
    fixture = ZulipFixture()
    fixture.members.append(12)
    channel = ZulipChannel(CONFIG, MessageBus())
    fixture.attach(channel, monkeypatch)
    with pytest.raises(ZulipError, match="exactly the bot and operator"):
        await channel.start()
    assert fixture.registrations == 0


async def test_binding_survives_rename_but_isolates_a_new_operator(monkeypatch):
    async def session_for(user_id, topic):
        fixture = ZulipFixture()
        fixture.members = [user_id, 90]
        channel = ZulipChannel({
            **CONFIG, "allowFrom": [str(user_id)], "topicBindings": {"daily": topic},
        }, MessageBus())
        fixture.attach(channel, monkeypatch)
        await fixture.publish(message(sender_id=user_id, subject=topic))
        task = asyncio.create_task(channel.start())
        try:
            return (await next_input(channel)).session_key
        finally:
            await channel.stop()
            await asyncio.gather(task, return_exceptions=True)

    original = await session_for(11, "Daily")
    assert original == await session_for(11, "Renamed")
    assert original != await session_for(12, "Daily")


@pytest.mark.parametrize(("field", "value", "error"), [
    ("bot_owner", 12, "owned by the configured operator"),
    ("bot_type", 2, "Use a Generic Bot"),
    ("subscriptions", [{"stream_id": 7}, {"stream_id": 8}], "subscribe only"),
    ("topics", [{"name": "daily"}, {"name": "Lab"}], "exact spelling"),
])
async def test_readonly_preflight_fails_closed(monkeypatch, field, value, error):
    fixture = ZulipFixture()
    setattr(fixture, field, value)
    channel = ZulipChannel({**CONFIG, "enabled": False}, MessageBus())
    fixture.attach(channel, monkeypatch)
    with pytest.raises(ZulipError, match=error):
        await channel.verify_setup()
    assert fixture.registrations == 0 and fixture.sent == []


async def test_readonly_preflight_without_queue(monkeypatch):
    fixture = ZulipFixture()
    channel = ZulipChannel({**CONFIG, "enabled": False}, MessageBus())
    fixture.attach(channel, monkeypatch)
    await channel.verify_setup()
    assert not channel.is_running and fixture.registrations == 0
    assert fixture.sent == []


async def test_register_authentication_failure_is_terminal(monkeypatch):
    fixture = ZulipFixture()
    fixture.register_status = 401
    channel = ZulipChannel(CONFIG, MessageBus())
    fixture.attach(channel, monkeypatch)
    with pytest.raises(ZulipError, match="HTTP 401"):
        await asyncio.wait_for(channel.start(), 1)
    assert fixture.registrations == 1 and not channel.is_running


def test_setup_validates_without_returning_the_key():
    context = ChannelValidationContext()
    assert validate_setup(CONFIG, context)["status"] == "configured"
    for changes in (
        {"allowFrom": ["*"]}, {"site": "https://example.zulipchat.com@evil.invalid"},
        {"topicBindings": {"daily": "Daily", "other": "daily"}},
    ):
        payload = validate_setup({**CONFIG, **changes}, context)
        assert payload["status"] != "configured"
        assert CONFIG["apiKey"] not in str(payload)


@pytest.mark.skipif(os.getenv("NANOBOT_TEST_MAGPIE") != "1", reason="Requires local Magpie and hosted Devin")
async def test_devin_restarts_with_distinct_topic_history(tmp_path, monkeypatch):
    from nanobot.agent.context import ContextBuilder
    from nanobot.agent.loop import AgentLoop
    from nanobot.agent.tools.registry import ToolRegistry
    from nanobot.channels.manager import ChannelManager
    from nanobot.config.schema import Config

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config = Config.model_validate({
        "channels": {"zulip": CONFIG},
        "agents": {"defaults": {
            "workspace": str(workspace), "provider": "custom", "model": "devin/swe-2-1",
            "langfuseEnabled": False, "dream": {"enabled": False}, "idleCompactAfterMinutes": 0,
        }},
        "providers": {"custom": {
            "apiBase": "http://127.0.0.1:3425/v1", "apiKey": "fixture-provider-key",
            "api": {"supportedApis": ["chat_completions"]},
        }},
        "gateway": {"heartbeat": {"enabled": False}},
        "tools": {"restrictToWorkspace": True, "exec": {"enable": False}},
    })

    async def run_phase(messages, expected):
        bus = MessageBus()
        tools = ToolRegistry()
        agent = AgentLoop.from_config(config, bus, context_builder=ContextBuilder(workspace), tool_registry=tools)
        for tool_name in tools.tool_names:
            tools.unregister(tool_name)
        manager = ChannelManager(config, bus, session_manager=agent.sessions)
        transport = ZulipFixture()
        transport.attach(manager.channels["zulip"], monkeypatch)
        await transport.publish(*messages)
        agent_task = asyncio.create_task(agent.run())
        channel_task = asyncio.create_task(manager.start_all())
        try:
            async with asyncio.timeout(90):
                while len(transport.sent) < len(expected):
                    await asyncio.sleep(0.05)
            replies = {row["topic"][0]: row["content"][0] for row in transport.sent}
            assert set(replies) == set(expected)
            for topic, value in expected.items():
                assert replies[topic].strip().strip("`.") == value
            return {row["key"] for row in await agent.sessions.state.list_sessions()}
        finally:
            await manager.stop_all()
            await channel_task
            agent.stop()
            await asyncio.wait_for(agent_task, 10)

    first = await run_phase([
        message(61, subject="Daily", content="Remember the code ALDER-581. Reply READY only."),
        message(62, subject="Lab", content="Remember the code MAPLE-263. Reply READY only."),
    ], {"Daily": "READY", "Lab": "READY"})
    second = await run_phase([
        message(63, subject="Daily", content="Reply with only the code I gave you earlier in this conversation."),
        message(64, subject="Lab", content="Reply with only the code I gave you earlier in this conversation."),
    ], {"Daily": "ALDER-581", "Lab": "MAPLE-263"})
    assert first == second
    assert len(second) == 2
    assert {key.rsplit(":", 1)[-1] for key in second} == {"daily", "lab"}
