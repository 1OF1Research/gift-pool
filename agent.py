"""Gift-pool assignment agent for Agentverse hosted agents (fresh, 2026-12-14).

Send one person per line; `!` starts exclusions. Example:

    seed: winter-2026
    Ana ! Ben
    Ben ! Ana
    Cleo
    Dev ! Eve
    Eve
    Fay

Everyone gives once and receives once, nobody draws themselves, exclusions
are honoured, and the draw is spread over the assignments that fit in
proportion to their exact counts: a subset DP counts the completions behind
each choice and the choice is taken in proportion to that count. The counts
are exact; the choice itself is drawn from a deterministic 64-bit-state
generator (SplitMix64, sampled by 128-bit rejection sampling), so realised
draws follow those proportions as closely as that generator's range allows
rather than to mathematical exactness. The same seed and input replay the same draw, in
this file and in the Rust core beside it. This code keeps no copy of the list; the chat
platform carrying a message may retain it under its own terms. No model is called, so a reply is the draw itself, not a paraphrase of one.

Limits: at most 20 people. The seed is a replay key, not secrecy - anyone
with the seed and the exact input can replay it, and the reply shows the
whole assignment, so the organiser should be the one who asks. Fairness holds for a seed settled before the draw is seen: because seeds replay, trying many seeds and keeping a liked result would cherry-pick it, so agree the seed first (for example the event date) and draw once.

Protocol shape follows Fetch.ai's first-party chat protocol guide
(docs.agentverse.ai, Enable the Chat Protocol): acknowledge first, then
answer. Hosted agents are run by Agentverse, so there is no run() block.
"""

import asyncio
import threading
import unicodedata
from datetime import datetime
from uuid import uuid4

MAX_PEOPLE = 20
ANSWER_TIMEOUT_SECONDS = 15  # venue guard; strict reply bound is 20s
_popcount = int.bit_count if hasattr(int, "bit_count") else lambda x: bin(x).count("1")
MASK64 = (1 << 64) - 1


class PoolError(Exception):
    pass


class _CountBusy(Exception):
    pass


# One large exact count at a time. Measured on an idle 4-core box
# (2026-12-16): one 20-person draw 2.22s, two in threads 9.06s, four
# 12.33s -- the GIL makes concurrent counts worse than serial, and a
# guard timeout cannot stop a thread already computing. Pools under 17
# (0.11s at 16) never wait for this lock.
_COUNT_LOCK = threading.Lock()
_LARGE_POOL = 17


def _display_name(name):
    # NFC first: the same visible name can arrive composed or decomposed
    # from different keyboards (plant 2026-12-16: the two forms drew as two
    # people, and an exclusion in the other form was refused as unknown).
    return " ".join(unicodedata.normalize("NFC", name).split())


def _name_key(name):
    return unicodedata.normalize("NFC", _display_name(name).lower())


class Rng:
    """FNV-1a 64 over the seed, then SplitMix64. Identical to the Rust core."""

    def __init__(self, seed):
        h = 0xCBF29CE484222325
        for b in seed.encode():
            h = ((h ^ b) * 0x00000100000001B3) & MASK64
        self.state = h

    def next_u64(self):
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, bound):
        if bound == 1:
            return 0
        limit = (1 << 128) - 1 - ((1 << 128) % bound)
        while True:
            v = (self.next_u64() << 64) | self.next_u64()
            if v <= limit:
                return v % bound


class Pool:
    def __init__(self, names, exclusions):
        # Collapse inner whitespace: "Ana  Lee" is "Ana Lee" (plant 2026-12-16:
        # duplicate escaped, matching exclusion refused as unknown).
        self.names = [_display_name(n) for n in names]
        if any(not n for n in self.names):
            raise PoolError("a name is empty")
        if len(self.names) < 2:
            raise PoolError("a gift pool needs at least 2 people")
        if len(self.names) > MAX_PEOPLE:
            raise PoolError(
                f"{len(self.names)} people is more than this exact draw handles "
                f"({MAX_PEOPLE}); split the pool"
            )
        index = {}
        for i, n in enumerate(self.names):
            if _name_key(n) in index:
                raise PoolError(f'"{n}" appears more than once')
            index[_name_key(n)] = i
        n = len(self.names)
        self.allowed = [((1 << n) - 1) & ~(1 << i) for i in range(n)]
        for giver, receiver in exclusions:
            for who in (giver, receiver):
                if _name_key(who) not in index:
                    raise PoolError(f'exclusion names "{who.strip()}", who is not in the pool')
            self.allowed[index[_name_key(giver)]] &= ~(1 << index[_name_key(receiver)])

    def _counts(self, wait_seconds=None):
        if len(self.names) < _LARGE_POOL:
            return self._count_now()
        if wait_seconds is None:
            with _COUNT_LOCK:
                return self._count_now()
        if not _COUNT_LOCK.acquire(timeout=max(0.0, wait_seconds)):
            raise _CountBusy  # no count started, so no thread outlives the guard
        try:
            return self._count_now()
        finally:
            _COUNT_LOCK.release()

    def _count_now(self):
        n = len(self.names)
        dp = [0] * (1 << n)
        dp[(1 << n) - 1] = 1
        allowed = self.allowed
        popcount = _popcount
        for mask in range((1 << n) - 2, -1, -1):
            giver = popcount(mask)
            if giver >= n:
                continue
            options = allowed[giver] & ~mask
            total = 0
            while options:
                low = options & -options
                options ^= low
                total += dp[mask | low]
            dp[mask] = total
        return dp

    def total_assignments(self):
        return self._counts()[0]

    def _impossible_reason(self):
        for i, a in enumerate(self.allowed):
            if a == 0:
                return f"{self.names[i]} is excluded from everyone"
        for r in range(len(self.names)):
            if all(a & (1 << r) == 0 for a in self.allowed):
                return f"nobody is allowed to give to {self.names[r]}"
        return ("the exclusions overlap so some group has fewer possible "
                "receivers than givers; loosen one exclusion")

    def draw(self, seed):
        return self.draw_with_total(seed)[1]

    def draw_with_total(self, seed, count_wait_seconds=None):
        """(total assignments, draw) from ONE exact count.

        The count is the whole cost at 20 people, so a reply that needs
        both numbers must not run it twice.
        """
        dp = self._counts(count_wait_seconds)
        if dp[0] == 0:
            raise PoolError(f"no assignment fits these exclusions: {self._impossible_reason()}")
        rng = Rng(seed)
        mask, out = 0, []
        for giver in range(len(self.names)):
            pick = rng.below(dp[mask])
            options = self.allowed[giver] & ~mask
            while True:
                r = (options & -options).bit_length() - 1
                options &= options - 1
                behind = dp[mask | (1 << r)]
                if pick < behind:
                    out.append(r)
                    mask |= 1 << r
                    break
                pick -= behind
        return dp[0], out


def _strip_leading_mention(text):
    # ASI:One prepends an @mention of this agent's own address to every
    # message it delivers (live test 2026-12-17 ~23:49Z: the agent
    # received the mention and the message as one text, and parse read
    # the joined first line as a name longer than 80 characters). The
    # mention is addressing, not a person: drop one leading "@token"
    # plus the whitespace after it. Only at the very start of the
    # message -- a "@" anywhere else keeps the existing behaviour.
    if text.startswith("@"):
        parts = text.split(None, 1)
        if len(parts) == 1:
            return ""
        return parts[1]
    return text


def parse(text):
    # Bounded, printable input only: a chat paste is untrusted, and the
    # reply echoes names and seed. Same bounds as the Rust core.
    if len(text) > 10000:
        raise PoolError("that message is longer than a gift pool needs (10000 characters)")
    for c in text:
        # Every Unicode format character, not a list: a list left U+2064
        # and U+061C free to make a visible duplicate look distinct
        # (plant 2026-12-16); U+034F is the combining grapheme joiner.
        if (ord(c) < 32 and c not in "\n\r\t") or 127 <= ord(c) <= 159 \
                or unicodedata.category(c) == "Cf" or c in "\u034f\u2028\u2029":
            raise PoolError("that message holds a control or direction character; send plain text")
    # The platform's leading @mention comes off before any grammar
    # processing; the bounds above still read the message as delivered.
    text = _strip_leading_mention(text)
    # One entry grammar in both languages: newlines (any ending) or
    # semicolons, so the venue's one-line example prompt draws too.
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(";", "\n")
    seed, seen_seed, names, exclusions = "gift-pool", False, [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line in ("```", "```text", "```txt"):
            continue
        if line.startswith("#") or line.startswith("```"):
            # Undocumented comment/fence-content lines were silently
            # dropped (plant 2026-12-16: "# Ana" and "```Ana" drew
            # without Ana); refuse rather than lose a person.
            raise PoolError("a line starting with # or carrying text on a code fence cannot be read; send one person per line in plain text")
        if line[:2] in ("- ", "* "):  # a pasted bullet list
            line = line[2:].strip()
        seed_rest = None
        if line[:4].lower() == "seed":
            after = line[4:].lstrip(" \t")
            if after.startswith(":"):
                seed_rest = after[1:]
        if seed_rest is not None:
            # "seed : winter" was silently drawn as a person (plant
            # 2026-12-16); a name like "Seeds: Ana" still stays a person.
            if seen_seed:
                raise PoolError("the seed is given more than once; keep one seed line")
            seen_seed = True
            seed = seed_rest.strip()
            if not seed:
                raise PoolError("the seed line is empty; write a seed or remove the line")
            if len(seed) > 128:
                raise PoolError("the seed is longer than 128 characters")
            continue
        name, sep, excl = line.partition("!")
        name = name.strip()
        if not name:
            raise PoolError(f"could not read this line: {line}")
        if len(name) > 80:
            raise PoolError("a name is longer than 80 characters")
        if "," in name:
            # Commas separate exclusions, so a comma name can never be
            # named there (plant 2026-12-16: "Dev ! Lee, Ana" excluded
            # Lee and Ana, leaving "Lee, Ana" drawable); refuse plainly.
            raise PoolError("a name holds a comma, which separates exclusions; write that name without a comma")
        if "->" in name or "\u2192" in name:
            # The reply reads "giver -> receiver", so an arrow inside a
            # name makes the assignment ambiguous (plant 2026-12-16).
            raise PoolError("a name holds an arrow, which the reply uses between giver and receiver; write that name without an arrow")
        if sep:
            listed = [e.strip() for e in excl.split(",")]
            if any(not e for e in listed):
                raise PoolError(f"the exclusion list after {name} has an empty entry; name everyone or remove the extra comma")
            if not listed:
                raise PoolError(f"the ! after {name} lists nobody; name an exclusion or remove it")
            exclusions += [(name, e) for e in listed]
        names.append(name)
    return seed, Pool(names, exclusions)


HELP = (
    "You are chatting with this agent through ASI:One chat. Fair, in plain words: everyone gives once, "
    "receives once, and nobody draws themselves, and every assignment that fits your rules is equally likely. "
    "Send one person per line (or one line separated by semicolons), with ! before anyone they must not draw. "
    "For example:\n\nseed: winter-2026\nAna ! Ben\nBen ! Ana\nCleo\nDev ! Eve\nEve\nFay\n\n"
    "Everyone gives once and receives once, nobody draws themselves, and the "
    "draw is evenly spread over every assignment that fits your exclusions. "
    "Up to 20 people. This agent keeps no copy of your list; the chat platform may retain messages under its own terms. The reply shows the whole "
    "assignment, so ask as the organiser. Agree the seed before drawing "
    "and draw once: trying many seeds and keeping a liked result would "
    "cherry-pick it."
)


def answer(text, count_wait_seconds=None):
    if not text or text.strip().lower() in ("help", "hi", "hello", "?"):
        return HELP
    if not _strip_leading_mention(text).strip() and text.startswith("@"):
        # The message was only the platform's @mention, with nothing
        # after it: that is addressing, not a pool -- help text, and
        # never a claimed draw.
        return HELP
    try:
        seed, pool = parse(text)
        total, draw = pool.draw_with_total(seed, count_wait_seconds)
    except PoolError as e:
        return f"That pool cannot be drawn yet: {e}.\n\n{HELP}"
    lines = [f"{pool.names[g]} -> {pool.names[r]}" for g, r in enumerate(draw)]
    return (
        "Fair, in plain words: everyone gives once, receives once, and nobody draws "
        "themselves, and every assignment that fits your rules is equally likely. "
        "You are chatting with this agent through ASI:One chat. "
        f"Drawn with seed \"{seed}\", evenly from the {total} "
        f"{'assignment' if total == 1 else 'assignments'} that "
        f"{'fits' if total == 1 else 'fit'} your rules. "
        f"Same seed and same list replay this exact draw.\n\n"
        + "\n".join(lines)
    )


async def guarded_answer(text, timeout=ANSWER_TIMEOUT_SECONDS, fn=None):
    """Answer off the event loop, inside the venue 15s guard.

    On timeout the reply is a plain fallback; the worker thread itself
    cannot be cancelled, so this bounds the reply, not the compute.
    """
    try:
        if fn is not None:
            return await asyncio.wait_for(asyncio.to_thread(fn, text), timeout)
        # Queue for a large count only inside the guard: a pool that
        # cannot start in time gets the plain busy reply below instead
        # of computing after its reply has already been sent.
        return await asyncio.wait_for(
            asyncio.to_thread(answer, text, max(0.0, timeout - 1.0)), timeout)
    except _CountBusy:
        return ("Another large pool is being drawn right now, so this one "
                "was not started and no draw is claimed. Send the same list "
                "again in a moment; the same seed will still replay the "
                "same draw.")
    except asyncio.TimeoutError:
        return ("That pool took longer than this agent's 15-second reply guard, "
                "so no draw is claimed. Split the pool or send fewer people, "
                "and the same seed will still replay that smaller draw.")
    except Exception:
        # Acknowledgement already sent: an unexpected fault must still
        # get a reply inside the bound, never silence or a claimed draw.
        return ("That pool could not be drawn because of an unexpected "
                "fault, so no draw is claimed. Please send the list again "
                "in plain text, one person per line.")

try:
    from uagents import Agent, Context, Protocol
    from uagents_core.contrib.protocols.chat import (
        ChatAcknowledgement,
        ChatMessage,
        TextContent,
        chat_protocol_spec,
    )
except ImportError:  # local tests run the draw without the platform
    Agent = None

if Agent is not None:
    agent = Agent()
    protocol = Protocol(spec=chat_protocol_spec)

    @protocol.on_message(ChatMessage)
    async def handle_message(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(
            sender,
            ChatAcknowledgement(timestamp=datetime.now(), acknowledged_msg_id=msg.msg_id),
        )
        await ctx.send(
            sender,
            ChatMessage(
                timestamp=datetime.utcnow(),
                msg_id=uuid4(),
                content=[TextContent(type="text", text=await guarded_answer(msg.text() or ""))],
            ),
        )

    @protocol.on_message(ChatAcknowledgement)
    async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    agent.include(protocol, publish_manifest=True)
