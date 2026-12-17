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
