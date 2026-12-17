import sys
from agent import Pool, PoolError, parse

def refused(text):
    try:
        parse(text)
    except PoolError:
        return
    raise AssertionError(f"accepted: {text!r}")

def nfc_dup(): refused("José\nJosé\nBen\nCleo")
def nfc_exclusion():
    seed, p = parse("Ana ! José\nJosé\nBen\nCleo")
    assert p.names[1] == "José"
    assert not (p.allowed[0] >> 1) & 1
def invisible_2064(): refused("Ana\nAna\u2064\nBen\nCleo")
def arabic_mark_061c(): refused("Ana\u061c\nBen\nCleo")
def grapheme_joiner_034f(): refused("Ana\u034f\nBen\nCleo")
def seed_space_colon():
    seed, p = parse("seed : winter-2026\nAna\nBen\nCleo")
    assert seed == "winter-2026" and p.names == ["Ana", "Ben", "Cleo"]
def seed_tab_colon():
    seed, p = parse("Seed\t: winter\nAna\nBen")
    assert seed == "winter" and len(p.names) == 2
def arrow_ascii(): refused("Ana -> Ben\nBen\nCleo\nDev")
def arrow_unicode(): refused("Ana → Ben\nBen\nCleo\nDev")
# proved bounds / narrowness
def seeds_name_kept():
    _, p = parse("Seeds: Ana\nBen\nCleo"); assert p.names[0] == "Seeds: Ana"
def twenty_one(): refused("\n".join(f"p{i}" for i in range(21)))
def twenty_parse():
    _, p = parse("\n".join(f"p{i}" for i in range(20))); assert len(p.names) == 20
def name_80():
    _, p = parse("a"*80 + "\nBen"); assert len(p.names[0]) == 80
def seed_128():
    seed, _ = parse("seed: " + "s"*128 + "\nAna\nBen"); assert len(seed) == 128
def text_10000():
    t = "Ana\nBen\n"; _, p = parse(t + " "*(10000-len(t))); assert len(p.names) == 2
def self_dup_exclusions():
    a = Pool(["Ana","Ben","Cleo","Dev"], [("Ana","Ana"),("Ana","Ben"),("Ana","Ben")])
    b = Pool(["Ana","Ben","Cleo","Dev"], [("Ana","Ben")])
    assert a.allowed == b.allowed and a.total_assignments() == b.total_assignments()
def nbsp_dup(): refused("Ana\u00a0Lee\nAna Lee\nBen")
def tab_dup(): refused("Ana\tLee\nAna Lee\nBen")
def second_bang(): refused("Ana ! Ben ! Cleo\nBen\nCleo")
def two_people(): assert Pool(["Ana","Ben"], []).draw_with_total("s") == (1, [1,0])

CASES = [nfc_dup, nfc_exclusion, invisible_2064, arabic_mark_061c,
 grapheme_joiner_034f, seed_space_colon, seed_tab_colon, arrow_ascii,
 arrow_unicode, seeds_name_kept, twenty_one, twenty_parse, name_80, seed_128,
 text_10000, self_dup_exclusions, nbsp_dup, tab_dup, second_bang, two_people]

if __name__ == "__main__":
    fails = 0
    for fn in CASES:
        try:
            fn(); print(f"PASS {fn.__name__}")
        except Exception as e:
            fails += 1; print(f"FAIL {fn.__name__}: {type(e).__name__} {e}")
    print(f"{len(CASES)-fails}/{len(CASES)}")
    sys.exit(1 if fails else 0)
