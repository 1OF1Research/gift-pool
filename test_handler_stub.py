"""Local wiring check for agent.py's hosted handler, with stub platform types.

Python rather than Rust because the hosted wrapper is Python and this must
import it. Sensitivity: stubs prove handler order and reply shape only.
They prove nothing about the real uAgents package, Agentverse hosting,
indexing, acknowledgement latency, or ASI:One routing.
"""
import asyncio
import sys
import time
import types
from datetime import datetime
from uuid import uuid4


class TextContent:
    def __init__(self, type, text):
        self.type, self.text = type, text


class ChatMessage:
    def __init__(self, timestamp, msg_id, content):
        self.timestamp, self.msg_id, self.content = timestamp, msg_id, content

    def text(self):
        return " ".join(c.text for c in self.content if c.type == "text")


class ChatAcknowledgement:
    def __init__(self, timestamp, acknowledged_msg_id):
        self.timestamp, self.acknowledged_msg_id = timestamp, acknowledged_msg_id


class Protocol:
    def __init__(self, spec=None):
        self.spec, self.handlers = spec, {}

    def on_message(self, kind):
        def register(fn):
            self.handlers[kind] = fn
            return fn
        return register


class Agent:
    def __init__(self):
        self.included = None

    def include(self, protocol, publish_manifest=False):
        self.included = (protocol, publish_manifest)


uagents = types.ModuleType("uagents")
uagents.Agent, uagents.Context, uagents.Protocol = Agent, object, Protocol
chat = types.ModuleType("uagents_core.contrib.protocols.chat")
chat.ChatAcknowledgement = ChatAcknowledgement
chat.ChatMessage = ChatMessage
chat.TextContent = TextContent
chat.chat_protocol_spec = "stub-spec"
for name in ("uagents_core", "uagents_core.contrib", "uagents_core.contrib.protocols"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["uagents"] = uagents
sys.modules["uagents_core.contrib.protocols.chat"] = chat

import agent as hosted  # noqa: E402  (stubs must land first)


class Ctx:
    def __init__(self):
        self.sent = []

    async def send(self, sender, msg):
        self.sent.append((sender, msg, time.monotonic()))


def run_one(text):
    ctx = Ctx()
    incoming = ChatMessage(datetime.now(), uuid4(), [TextContent("text", text)])
    start = time.monotonic()
    asyncio.run(hosted.protocol.handlers[ChatMessage](ctx, "sender-1", incoming))
    return ctx, incoming, start


def test_manifest_and_handlers():
    assert hosted.agent.included == (hosted.protocol, True)
    assert set(hosted.protocol.handlers) == {ChatMessage, ChatAcknowledgement}


def test_ack_first_then_pinned_draw():
    ctx, incoming, start = run_one(
        "seed: winter-2026; Ana ! Ben; Ben ! Ana; Cleo; Dev ! Eve; Eve; Fay")
    assert [type(m) for _, m, _ in ctx.sent] == [ChatAcknowledgement, ChatMessage]
    assert ctx.sent[0][1].acknowledged_msg_id == incoming.msg_id
    assert ctx.sent[0][2] - start < 1.0  # local stub only, not a live claim
    body = ctx.sent[1][1].text()
    assert "140 assignments" in body and "Ana -> Cleo" in body and "Fay -> Eve" in body
    assert all(s == "sender-1" for s, _, _ in ctx.sent)


def test_help_impossible_and_ack_handler_quiet():
    for text, needle in (("help", "one person per line"),
                         ("Ana ! Ben\nBen", "cannot be drawn yet"),
                         ("", "one person per line")):
        ctx, _, _ = run_one(text)
        assert needle in ctx.sent[1][1].text()
    ctx = Ctx()
    asyncio.run(hosted.protocol.handlers[ChatAcknowledgement](
        ctx, "sender-1", ChatAcknowledgement(datetime.now(), uuid4())))
    assert ctx.sent == []


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(name, "ok")
