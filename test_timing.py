import asyncio
import time

import agent
from agent import answer, guarded_answer

BIG = "\n".join(f"p{i}" for i in range(20))
SMALL = "Ana\nBen\nCleo\nDev"


def test_busy_large_pool_gets_plain_fallback_without_drawing():
    # Plant 2026-12-16 (Parallax): 2 concurrent 20-person draws 9.06s,
    # 4 concurrent 12.33s, and a guard timeout left the thread computing.
    assert agent._COUNT_LOCK.acquire(blocking=False)
    try:
        start = time.perf_counter()
        out = asyncio.run(guarded_answer(BIG, timeout=1.2))
        elapsed = time.perf_counter() - start
        assert "Another large pool" in out and "no draw is claimed" in out, out
        assert "->" not in out
        assert elapsed < 1.2, elapsed  # answered inside the guard, DP never started
        # A small pool does not queue behind a large exact count.
        assert "->" in answer(SMALL)
    finally:
        agent._COUNT_LOCK.release()


def test_large_pool_still_exact_after_lock():
    out = answer("seed: big\n" + BIG)
    assert "895014631192902121 assignments" in out
    assert "p0 -> p3" in out and "p19 -> p17" in out


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(name, "ok")
