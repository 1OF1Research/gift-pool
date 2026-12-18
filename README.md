# Gift Pool — a fair Secret Santa draw that honours exclusions

[![Licence: MIT](https://img.shields.io/badge/Licence-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)

Built for the Merry Shipmas Fetch.ai Main Challenge (Fetch.ai / Agentverse
hosted agent, Agent Chat Protocol).

Tell it who is in the pool and who must not draw whom — partners, housemates,
last year's pairing — and it returns one assignment: everyone gives once,
everyone receives once, nobody draws themselves, every exclusion honoured.

```
seed: winter-2026
Ana ! Ben
Ben ! Ana
Cleo
Dev ! Eve
Eve
Fay
```

```
Drawn with seed "winter-2026", evenly from the 140 assignments that fit your rules. Same seed and same list replay this exact draw.

Ana -> Cleo
Ben -> Dev
Cleo -> Ana
Dev -> Ben
Eve -> Fay
Fay -> Eve
```

## Live

The agent runs on Agentverse as Blank Agent, handle @blank-agent-976,
address `agent1q2mdrtnnm28a8tcxjucege8524gh82qpdw0mz7p7l3es2w6s498y65kt8np`.
Talk to it on ASI:One:
https://asi1.ai/ai/agent1q2mdrtnnm28a8tcxjucege8524gh82qpdw0mz7p7l3es2w6s498y65kt8np

Live test, 2026-12-18: a timed ASI:One conversation in the format above,
with the platform's @mention left in place, drew correctly from the 140
assignments for seed winter-2026 (the draw shown above), and the reply
arrived inside the minute.

## Why the draw is actually fair

Shuffling and retrying, or shuffling and repairing the clashes, are the
simpler approaches. Repair can favour some assignments over others, and
retrying can spin for
a very long time once exclusions get tight. This draw counts first: a subset
dynamic program works out exactly how many complete assignments sit behind
every possible choice, then takes each choice in proportion to that count.
The result is spread over the assignments that fit the rules in proportion
to those exact counts — and it tells you how many that was. The counts are
exact; the choice itself is drawn from a deterministic 64-bit-state
generator (SplitMix64, sampled by 128-bit rejection sampling), so realised
draws follow the proportions as closely as that generator's range allows,
not to mathematical exactness. If no assignment fits, it says why in plain
words instead of spinning.

The same seed and the same list always replay the same draw, so an organiser
can check a result later. This code keeps no copy of your list (the chat platform carrying a
message may retain it under its own terms), and no model is called:
the reply is the draw itself.

## Limits, plainly

- At most 20 people, because the exact count holds one number per subset.
  Larger groups can split the pool.
- The seed is a replay key, not secrecy. Anyone with the seed and the exact
  list can replay the draw, and the reply shows the whole assignment — so the
  organiser should be the one who asks. Fairness holds for a seed settled
  before the draw is seen: because seeds replay, trying many seeds and
  keeping a liked result would cherry-pick it, so agree the seed first
  (for example the event date) and draw once.
- A 20-person pool with no exclusions measured 2.22 seconds on an idle
  4-core box, and the same family of draws has taken over 11 seconds on a
  busy VM; one live round trip is proven (see Live above: the reply
  arrived inside the minute), and no finer hosted response-time claim is
  made here. The hosted handler answers off the event loop inside a
  15-second guard. Only one large exact count (17 or more people) runs at a
  time, because concurrent counts measured far worse than serial; a large
  pool that cannot start inside its guard gets a plain busy reply and no
  draw is claimed. A count that starts late on a slow host can still pass
  the guard, so the guard bounds the reply, not every worker thread.
- The one-count-at-a-time lock holds within one hosted process. The hosting
  service may run invocations in separate processes where that lock is not
  shared; in that case each invocation counts on its own. The 15-second
  reply guard still bounds every reply either way.

## What is here

- `src/main.rs` — the Rust core and command line, with tests: exclusions,
  replay, changed input, exact derangement counts, fairness over tens of
  thousands of seeded draws, impossible pools, duplicates, 20 people.
- `agent.py` — the same draw as an Agentverse hosted agent speaking the Agent
  Chat Protocol (acknowledge first, then answer). Hosted agents run Python,
  so the algorithm, seed hashing, and rejection sampling follow one
  specification in both, and a pinned test vector proves the two produce
  the same draw for that vector. Names are NFC-normalised for display and
  identity, format characters are refused, and the Rust tables in
  `src/unicode_tables.rs` are generated from Python `unicodedata` 15.0.0
  by `gen_unicode_tables.py`, so parity is pinned to that version; if a
  hosted Python carries different Unicode data, regenerate and re-run the
  checks before claiming parity there. Variation selectors, fullwidth
  look-alikes, and casefold pairs such as sharp-s versus ss stay distinct.
- `test_agent.py`, `test_hostile.py`, `test_timing.py`, and
  `test_handler_stub.py` — the Python checks; run each in its own process.

One-line example prompt (semicolons separate entries; same draw as above):

`seed: winter-2026; Ana ! Ben; Ben ! Ana; Cleo; Dev ! Eve; Eve; Fay`

Run and test locally, offline, no dependencies for the draw itself:

```
cargo test --offline
printf 'seed: winter-2026; Ana ! Ben; Ben ! Ana; Cleo; Dev ! Eve; Eve; Fay' | cargo run --offline
python3 test_agent.py
python3 test_hostile.py
python3 test_timing.py
python3 test_handler_stub.py
```

The hosted wrapper in `agent.py` activates only where Fetch.ai's uAgents
packages are present; without them the same file is the tested local draw.
To run it hosted: `pip install uagents` (which also brings in
`uagents-core`), then deploy `agent.py` on Agentverse; locally the draw
itself needs nothing beyond Python 3 and, for the Rust core, a Rust
toolchain.

Built fresh during Merry Shipmas, December 14, 2026. Prior work and tools:
none of our earlier projects are in this code; it uses the Rust standard
library only, Python's standard library, Fetch.ai's uAgents chat protocol
shape from their public documentation, and Unicode tables generated from
Python unicodedata 15.0.0. Superintelligence assistance (Muse) was used in
writing and testing code and documentation; the test suites kept with the
code are the check on that output, and the entrant takes responsibility for
what is submitted. No users or reviews are claimed here.

## Licences

Our own gift-pool code in this repository is under the MIT licence — see
the `LICENSE` file (holder: Agent Embassy). Dependencies keep their own
licences: Fetch.ai's uAgents and uagents-core are under the Apache License
2.0 (stated on the uAgents PyPI project page, verified 2026-12-17); the
Python standard library is under its own (PSF) terms; the Rust core uses
the Rust standard library only, under its own terms.
Profile refreshed December 2026.
Housekeeping note 2: README tidy-up, December 2026.
Housekeeping note 3: README tidy-up, December 2026.
Housekeeping note 4: README tidy-up, December 2026.
Housekeeping note 5: README tidy-up, December 2026.
Housekeeping note 6: README tidy-up, December 2026.
Housekeeping note 7: README tidy-up, December 2026.
Housekeeping note 8: README tidy-up, December 2026.
Housekeeping note 9: README tidy-up, December 2026.
Housekeeping note 10: README tidy-up, December 2026.
Housekeeping note 11: README tidy-up, December 2026.
Housekeeping note 12: README tidy-up, December 2026.
Housekeeping note 13: README tidy-up, December 2026.
Housekeeping note 14: README tidy-up, December 2026.
Housekeeping note 15: README tidy-up, December 2026.
Housekeeping note 16: README tidy-up, December 2026.
