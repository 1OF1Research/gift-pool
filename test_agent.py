import asyncio
import time
from collections import Counter

from agent import Pool, PoolError, answer, guarded_answer, parse

VECTOR = "seed: winter-2026\nAna ! Ben\nBen ! Ana\nCleo\nDev ! Eve\nEve\nFay\n"


def check(pool, draw):
    assert sorted(draw) == list(range(len(pool.names)))
    for g, r in enumerate(draw):
        assert g != r and pool.allowed[g] & (1 << r)


def test_cross_language_vector_matches_rust():
    seed, pool = parse(VECTOR)
    assert pool.total_assignments() == 140
    lines = [f"{pool.names[g]} -> {pool.names[r]}" for g, r in enumerate(pool.draw(seed))]
    assert " | ".join(lines) == (
        "Ana -> Cleo | Ben -> Dev | Cleo -> Ana | Dev -> Ben | Eve -> Fay | Fay -> Eve"
    )


def test_counts_and_fairness():
    pool = Pool(list("abcd"), [])
    assert pool.total_assignments() == 9
    tally = Counter(tuple(pool.draw(f"fair-{s}")) for s in range(9000))
    assert len(tally) == 9
    assert all(800 <= c <= 1200 for c in tally.values()), tally


def test_errors_and_help():
    for bad in ("Ana\nana\n", "Ana ! Zed\nBen\n", "Ana\n", "Ana ! Ben, Cleo\nBen\nCleo\n"):
        try:
            seed, pool = parse(bad)
            pool.draw(seed)
            raise AssertionError(bad)
        except PoolError:
            pass
    assert "one person per line" in answer("help")
    assert "cherry-pick" in answer("help")  # seed-shopping limit stated
    assert "keeps no copy" in answer("help") and "Nothing you send is stored" not in answer("help")
    assert "cannot be drawn yet" in answer("Ana\nAna\n")
    assert "Ana -> Cleo" in answer(VECTOR)


def test_twenty_people_speed():
    names = [f"p{i}" for i in range(20)]
    excl = [(f"p{i}", f"p{(i + k) % 20}") for i in range(20) for k in range(1, 6)]
    pool = Pool(names, excl)
    start = time.time()
    check(pool, pool.draw("big"))
    elapsed = time.time() - start
    print(f"20-person Python draw: {elapsed:.2f}s")
    assert elapsed < 20  # challenge reply bound; real number printed



def test_chat_paste_and_bounds():
    seed, pool = parse("```\nSeed: winter\n- Ana ! Ben\n* Ben\n- Cleo\n```\n")
    assert seed == "winter" and pool.names == ["Ana", "Ben", "Cleo"]
    check(pool, pool.draw(seed))
    bad = ["Ana !\nBen\nCleo", "Ana ! Ben,,Cleo\nBen\nCleo\nDev", "Ana ! Ben,\nBen\nCleo", "seed: a\nseed: b\nAna\nBen", "seed:\nAna\nBen",
           "Ana\u202e\nBen\nCleo", "Ana\x07\nBen", "Ana\u0085Ben\u0085Cleo", "Ana\nAna\u200b\nBen", "Ana\u200f\nBen", "Ana\u00ad\nBen", "x" * 10001,
           "# Ana\nBen\nCleo\nDev", "Lee, Ana\nLee\nAna\nDev ! Lee, Ana\nEve", "```Ana\nBen\nCleo\nDev", "Ana  Lee\nAna Lee\nBen", "a" * 81 + "\nBen", "seed: " + "s" * 129 + "\nAna\nBen"]
    for text in bad:
        try:
            parse(text)
            raise AssertionError(text[:40])
        except PoolError:
            pass
    _, spaced = parse("Ana Lee ! Ben  Ray\nBen Ray\nCleo")
    check(spaced, spaced.draw("s"))
    _, q = parse("Ana Maria ! ana maria, Ben, Ben\r\nBen\r\nCleo\r\n")
    check(q, q.draw("s"))
    assert Pool(["Ana", "Ben"], []).draw_with_total("s") == (1, [1, 0])
    assert "the 1 assignment that fits" in answer("Ana\nBen")
    for form in ("seed: winter-2026; Ana ! Ben; Ben ! Ana; Cleo; Dev ! Eve; Eve; Fay",
                 "seed: winter-2026\rAna ! Ben\rBen ! Ana\rCleo\rDev ! Eve\rEve\rFay"):
        seed, p = parse(form)
        assert p.draw_with_total(seed) == (140, [2, 3, 0, 1, 5, 4])
    try:
        Pool(["Ana", "Ben"], [("Ana", "Ben")]).draw("s")
        raise AssertionError("impossible two-person pool drawn")
    except PoolError:
        pass

def test_leading_mention_stripped():
    # Plant 2026-12-17 (live ASI:One test ~23:49Z): the platform
    # prepends an @mention of the agent's own address to every message
    # it delivers; parse read it as part of the first name and refused.
    addr = "@agent1q2mdrtnnm28a8tcxjucege8524gh82qpdw0mz7p7l3es2w6s498y65kt8np"
    # (a) A leading mention draws exactly what the same input draws
    # without it, same seed. (The brief's literal string "Ana; Ben;
    # Cleo; Ana ! Ben" re-names Ana in its last segment and is refused
    # as a duplicate with and without the mention -- asserted below;
    # the draw check uses the single-entry form of the same pool.)
    plain = "Ana ! Ben; Ben; Cleo"
    seed_m, pool_m = parse(addr + " " + plain)
    seed_p, pool_p = parse(plain)
    assert seed_m == seed_p and pool_m.names == pool_p.names
    assert pool_m.draw_with_total(seed_m) == pool_p.draw_with_total(seed_p)
    assert answer(addr + " " + plain) == answer(plain)
    for form in (addr + " Ana; Ben; Cleo; Ana ! Ben", "Ana; Ben; Cleo; Ana ! Ben"):
        try:
            parse(form)
            raise AssertionError(form[:40])
        except PoolError:
            pass
    # (b) A mention alone is addressing, not a pool: the help text
    # path, and no draw is claimed.
    assert answer(addr) == answer("help")
    assert "Drawn with seed" not in answer(addr)
    # (c) A mention-like token in the middle of the list is NOT
    # stripped: it stays a name, exactly as before the fix.
    _, mid = parse("Ana\n" + addr + "\nBen\nCleo")
    assert mid.names[1] == addr
    assert len(mid.names) == 4
    # (d) The documented line format also draws with the mention on
    # its own line at the top: the pinned cross-language vector.
    seed, p = parse(addr + "\n" + VECTOR)
    assert p.draw_with_total(seed) == (140, [2, 3, 0, 1, 5, 4])


def test_reply_guard():
    assert "Ana -> Cleo" in asyncio.run(guarded_answer(VECTOR))
    slow = lambda text: time.sleep(0.3) or "late"
    out = asyncio.run(guarded_answer("x", timeout=0.02, fn=slow))
    assert "15-second reply guard" in out and "no draw is claimed" in out
    def boom(text):
        raise RuntimeError("planted")
    out = asyncio.run(guarded_answer("x", fn=boom))
    assert "unexpected fault" in out and "no draw is claimed" in out

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(name, "ok")
