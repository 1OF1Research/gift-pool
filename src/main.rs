//! Gift-pool assignment core (fresh, 2026-12-14).
//!
//! Everyone gives once and receives once, nobody draws themselves, and
//! stated exclusions are honoured. The draw is *exactly uniform* over all
//! assignments that satisfy the rules: a subset DP counts the completions
//! behind every choice, and each choice is taken in proportion to that
//! count. (Shuffling and retrying is uniform too, but can spin for a very
//! long time when exclusions are tight, and greedy repair is not uniform.)
//! The same seed and the same input always replay the same draw, so an
//! organiser can check a result later. This code keeps no copy of the list.
//!
//! Limits, plainly: at most 20 people (the DP holds 2^n counts), and the
//! seed is a replay key, not a secret-keeping mechanism — anyone who knows
//! the seed and the exact input can replay the draw. Fairness holds for
//! a seed settled before the draw is seen: trying many seeds and keeping
//! a liked result would cherry-pick it, so agree the seed first and draw once.

use std::collections::HashMap;
use std::io::Read;

mod unicode;
mod unicode_tables;

pub const MAX_PEOPLE: usize = 20;

#[derive(Debug, PartialEq)]
pub enum PoolError {
    TooFew,
    TooMany(usize),
    Duplicate(String),
    UnknownExclusion(String),
    EmptyName,
    Impossible(String),
    BadLine(String),
    Invalid(String),
}

impl std::fmt::Display for PoolError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            PoolError::TooFew => write!(f, "a gift pool needs at least 2 people"),
            PoolError::TooMany(n) => {
                write!(f, "{n} people is more than this exact draw handles ({MAX_PEOPLE}); split the pool")
            }
            PoolError::Duplicate(n) => write!(f, "\"{n}\" appears more than once"),
            PoolError::UnknownExclusion(n) => {
                write!(f, "exclusion names \"{n}\", who is not in the pool")
            }
            PoolError::EmptyName => write!(f, "a name is empty"),
            PoolError::Impossible(why) => write!(f, "no assignment fits these exclusions: {why}"),
            PoolError::BadLine(l) => write!(f, "could not read this line: {l}"),
            PoolError::Invalid(m) => write!(f, "{m}"),
        }
    }
}

/// FNV-1a 64 over the seed text, then SplitMix64. Small, fully specified,
/// and identical in the Python hosted agent, so both replay the same draw.
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: &str) -> Self {
        let mut h: u64 = 0xcbf2_9ce4_8422_2325;
        for b in seed.as_bytes() {
            h ^= *b as u64;
            h = h.wrapping_mul(0x0000_0100_0000_01b3);
        }
        Rng(h)
    }
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    /// Uniform in 0..bound by rejection (bound > 0, fits u128 counts).
    pub fn below(&mut self, bound: u128) -> u128 {
        assert!(bound > 0);
        if bound == 1 {
            return 0;
        }
        // Draw 128 bits; reject the ragged top so every residue is equal.
        let rem = ((u128::MAX % bound) + 1) % bound; // 2^128 mod bound
        let limit = u128::MAX - rem;
        loop {
            let v = ((self.next_u64() as u128) << 64) | self.next_u64() as u128;
            if v <= limit {
                return v % bound;
            }
        }
    }
}

pub struct Pool {
    pub names: Vec<String>,
    /// allowed[giver] = bitmask of receivers
    pub allowed: Vec<u32>,
}

impl Pool {
    pub fn new(names: Vec<String>, exclusions: &[(String, String)]) -> Result<Pool, PoolError> {
        // NFC first, then collapse inner whitespace, as Python (plants
        // 2026-12-16: composed/decomposed forms drew as two people here
        // until parity; the seed is never normalised, so replay keys
        // stay byte-exact).
        let norm = |n: &str| unicode::nfc(n).split_whitespace().collect::<Vec<_>>().join(" ");
        let key = |n: &str| unicode::nfc(&unicode::lower(&norm(n)));
        let names: Vec<String> = names.iter().map(|n| norm(n)).collect();
        if names.iter().any(|n| n.is_empty()) {
            return Err(PoolError::EmptyName);
        }
        if names.len() < 2 {
            return Err(PoolError::TooFew);
        }
        if names.len() > MAX_PEOPLE {
            return Err(PoolError::TooMany(names.len()));
        }
        let mut index: HashMap<String, usize> = HashMap::new();
        for (i, n) in names.iter().enumerate() {
            if index.insert(key(n), i).is_some() {
                return Err(PoolError::Duplicate(n.clone()));
            }
        }
        let n = names.len();
        let mut allowed: Vec<u32> = (0..n).map(|i| ((1u32 << n) - 1) & !(1u32 << i)).collect();
        for (giver, receiver) in exclusions {
            let g = *index
                .get(&key(giver))
                .ok_or_else(|| PoolError::UnknownExclusion(giver.trim().to_string()))?;
            let r = *index
                .get(&key(receiver))
                .ok_or_else(|| PoolError::UnknownExclusion(receiver.trim().to_string()))?;
            allowed[g] &= !(1u32 << r);
        }
        Ok(Pool { names, allowed })
    }

    /// counts[mask] = assignments for the remaining givers, where mask is
    /// the receivers already taken and the next giver is popcount(mask).
    fn counts(&self) -> Vec<u128> {
        let n = self.names.len();
        let mut dp = vec![0u128; 1usize << n];
        dp[(1usize << n) - 1] = 1;
        for mask in (0..(1usize << n) - 1).rev() {
            let giver = mask.count_ones() as usize;
            if giver >= n {
                continue;
            }
            let mut options = self.allowed[giver] & !(mask as u32);
            let mut total = 0u128;
            while options != 0 {
                let r = options.trailing_zeros() as usize;
                options &= options - 1;
                total += dp[mask | (1usize << r)];
            }
            dp[mask] = total;
        }
        dp
    }

    pub fn total_assignments(&self) -> u128 {
        self.counts()[0]
    }

    fn impossible_reason(&self) -> String {
        for (i, a) in self.allowed.iter().enumerate() {
            if *a == 0 {
                return format!("{} is excluded from everyone", self.names[i]);
            }
        }
        for r in 0..self.names.len() {
            if self.allowed.iter().all(|a| a & (1u32 << r) == 0) {
                return format!("nobody is allowed to give to {}", self.names[r]);
            }
        }
        "the exclusions overlap so some group has fewer possible receivers than givers; loosen one exclusion".to_string()
    }

    /// One uniform draw. Returns receiver index per giver.
    pub fn draw(&self, seed: &str) -> Result<Vec<usize>, PoolError> {
        self.draw_with_total(seed).map(|(_, d)| d)
    }

    /// (total assignments, draw) from ONE exact count, as in the Python
    /// agent: the count is the whole cost at 20 people.
    pub fn draw_with_total(&self, seed: &str) -> Result<(u128, Vec<usize>), PoolError> {
        let dp = self.counts();
        if dp[0] == 0 {
            return Err(PoolError::Impossible(self.impossible_reason()));
        }
        let mut rng = Rng::new(seed);
        let n = self.names.len();
        let mut mask = 0usize;
        let mut out = vec![0usize; n];
        for giver in 0..n {
            let mut pick = rng.below(dp[mask]);
            let mut options = self.allowed[giver] & !(mask as u32);
            loop {
                let r = options.trailing_zeros() as usize;
                options &= options - 1;
                let behind = dp[mask | (1usize << r)];
                if pick < behind {
                    out[giver] = r;
                    mask |= 1usize << r;
                    break;
                }
                pick -= behind;
            }
        }
        Ok((dp[0], out))
    }
}

/// ASI:One prepends an @mention of the agent's own address to every
/// message it delivers (live test 2026-12-17 ~23:49Z: the mention and
/// the message arrived as one text, and parse read the joined first
/// line as a name longer than 80 characters). The mention is
/// addressing, not a person: drop one leading "@token" plus the
/// whitespace after it. Only at the very start of the message -- a "@"
/// anywhere else keeps the existing behaviour. Mirrors the Python agent.
fn strip_leading_mention(text: &str) -> &str {
    match text.strip_prefix('@') {
        Some(rest) => match rest.find(char::is_whitespace) {
            Some(i) => rest[i..].trim_start(),
            None => "",
        },
        None => text,
    }
}

/// Text form, one person per line; `!` starts exclusions, comma separated.
/// An optional first line `seed: anything` sets the replay seed.
pub fn parse(text: &str) -> Result<(String, Pool), PoolError> {
    // Bounded, printable input only: a chat paste is untrusted, and the
    // reply echoes names and seed. Same bounds as the Python agent.
    if text.chars().count() > 10_000 {
        return Err(PoolError::Invalid("that message is longer than a gift pool needs (10000 characters)".into()));
    }
    // Every Unicode format character, not a list: the list left U+2064,
    // U+061C and friends free to make a visible duplicate look distinct
    // (plants 2026-12-16); U+034F is the combining grapheme joiner.
    if text.chars().any(|c| ((c as u32) < 32 && !matches!(c, '\n' | '\r' | '\t')) || (127..=159).contains(&(c as u32))
        || unicode::is_format(c) || matches!(c, '\u{34f}' | '\u{2028}' | '\u{2029}')) {
        return Err(PoolError::Invalid("that message holds a control or direction character; send plain text".into()));
    }
    // The platform's leading @mention comes off before any grammar
    // processing; the bounds above still read the message as delivered.
    let text = strip_leading_mention(text);
    // One entry grammar in both languages: newlines (any ending) or
    // semicolons, so the venue's one-line example prompt draws too.
    let text = text.replace("\r\n", "\n").replace('\r', "\n").replace(';', "\n");
    let mut seed = String::from("gift-pool");
    let mut seen_seed = false;
    let mut names = Vec::new();
    let mut exclusions = Vec::new();
    for raw in text.lines() {
        let mut line = raw.trim();
        if line.is_empty() || matches!(line, "```" | "```text" | "```txt") {
            continue;
        }
        if line.starts_with('#') || line.starts_with("```") {
            // Undocumented comment/fence-content lines were silently
            // dropped (plant 2026-12-16); refuse rather than lose a person.
            return Err(PoolError::Invalid("a line starting with # or carrying text on a code fence cannot be read; send one person per line in plain text".into()));
        }
        if let Some(rest) = line.strip_prefix("- ").or_else(|| line.strip_prefix("* ")) {
            line = rest.trim();
        }
        // "seed : winter" was silently drawn as a person (plant
        // 2026-12-16); spaces/tabs only, so "Seeds: Ana" and a
        // no-break space before the colon still stay people.
        let seed_rest = line.get(..4)
            .filter(|h| h.eq_ignore_ascii_case("seed"))
            .and_then(|_| line[4..].trim_start_matches([' ', '\t']).strip_prefix(':'));
        if let Some(rest) = seed_rest {
            if seen_seed {
                return Err(PoolError::Invalid("the seed is given more than once; keep one seed line".into()));
            }
            seen_seed = true;
            seed = rest.trim().to_string();
            if seed.is_empty() {
                return Err(PoolError::Invalid("the seed line is empty; write a seed or remove the line".into()));
            }
            if seed.chars().count() > 128 {
                return Err(PoolError::Invalid("the seed is longer than 128 characters".into()));
            }
            continue;
        }
        let (name, excl) = match line.split_once('!') {
            Some((a, b)) => (a.trim().to_string(), Some(b)),
            None => (line.to_string(), None),
        };
        if name.is_empty() {
            return Err(PoolError::BadLine(line.to_string()));
        }
        if name.chars().count() > 80 {
            return Err(PoolError::Invalid("a name is longer than 80 characters".into()));
        }
        if name.contains(',') {
            // Commas separate exclusions (plant 2026-12-16, as Python).
            return Err(PoolError::Invalid("a name holds a comma, which separates exclusions; write that name without a comma".into()));
        }
        if name.contains("->") || name.contains('\u{2192}') {
            // The reply reads "giver -> receiver" (plant 2026-12-16, as Python).
            return Err(PoolError::Invalid("a name holds an arrow, which the reply uses between giver and receiver; write that name without an arrow".into()));
        }
        if let Some(excl) = excl {
            let listed: Vec<&str> = excl.split(',').map(str::trim).collect();
            if listed.iter().any(|e| e.is_empty()) {
                return Err(PoolError::Invalid(format!("the exclusion list after {name} has an empty entry; name everyone or remove the extra comma")));
            }
            if listed.is_empty() {
                return Err(PoolError::Invalid(format!("the ! after {name} lists nobody; name an exclusion or remove it")));
            }
            for e in listed {
                exclusions.push((name.clone(), e.to_string()));
            }
        }
        names.push(name);
    }
    Ok((seed, Pool::new(names, &exclusions)?))
}

fn main() {
    let mut text = String::new();
    if std::io::stdin().read_to_string(&mut text).is_err() {
        eprintln!("could not read input");
        std::process::exit(2);
    }
    match parse(&text).and_then(|(seed, pool)| {
        pool.draw_with_total(&seed).map(|(total, d)| (seed, pool, total, d))
    }) {
        Ok((seed, pool, total, draw)) => {
            println!("seed: {seed}");
            println!("assignments that fit the rules: {total}");
            for (g, r) in draw.iter().enumerate() {
                println!("{} -> {}", pool.names[g], pool.names[*r]);
            }
        }
        Err(e) => {
            eprintln!("{e}");
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pool(names: &[&str], excl: &[(&str, &str)]) -> Pool {
        Pool::new(
            names.iter().map(|s| s.to_string()).collect(),
            &excl.iter().map(|(a, b)| (a.to_string(), b.to_string())).collect::<Vec<_>>(),
        )
        .unwrap()
    }

    fn check(p: &Pool, d: &[usize]) {
        let mut seen = vec![false; p.names.len()];
        for (g, r) in d.iter().enumerate() {
            assert_ne!(g, *r, "self draw");
            assert!(p.allowed[g] & (1u32 << r) != 0, "exclusion broken");
            assert!(!seen[*r], "receiver twice");
            seen[*r] = true;
        }
    }

    #[test]
    fn valid_draw_honours_exclusions() {
        let p = pool(&["Ana", "Ben", "Cleo", "Dev", "Eve"], &[("Ana", "Ben"), ("Ben", "Ana"), ("Cleo", "Dev")]);
        for s in 0..200 {
            check(&p, &p.draw(&format!("seed-{s}")).unwrap());
        }
    }

    #[test]
    fn deterministic_replay() {
        let p = pool(&["Ana", "Ben", "Cleo", "Dev", "Eve", "Fay"], &[("Ana", "Ben")]);
        assert_eq!(p.draw("winter").unwrap(), p.draw("winter").unwrap());
    }

    #[test]
    fn changed_seed_and_input_change_the_draw() {
        let p = pool(&["Ana", "Ben", "Cleo", "Dev", "Eve", "Fay", "Gil", "Hana"], &[]);
        let base = p.draw("winter").unwrap();
        assert!((0..20).any(|i| p.draw(&format!("other-{i}")).unwrap() != base));
        let q = pool(&["Ana", "Ben", "Cleo", "Dev", "Eve", "Fay", "Gil", "Hana"], &[("Ana", &p.names[base[0]])]);
        let changed = q.draw("winter").unwrap();
        check(&q, &changed);
        assert_ne!(changed[0], base[0]);
    }

    #[test]
    fn exact_counts() {
        // Derangements: !4 = 9, !5 = 44, !6 = 265.
        assert_eq!(pool(&["a", "b", "c", "d"], &[]).total_assignments(), 9);
        assert_eq!(pool(&["a", "b", "c", "d", "e"], &[]).total_assignments(), 44);
        assert_eq!(pool(&["a", "b", "c", "d", "e", "f"], &[]).total_assignments(), 265);
        assert_eq!(pool(&["a", "b"], &[]).total_assignments(), 1);
    }

    #[test]
    fn fairness_uniform_over_assignments() {
        // 4 people, 9 valid assignments. 18,000 seeded draws: each
        // assignment near 2,000. A greedy or repair draw fails this.
        let p = pool(&["a", "b", "c", "d"], &[]);
        let mut tally: HashMap<Vec<usize>, u32> = HashMap::new();
        for s in 0..18_000 {
            *tally.entry(p.draw(&format!("fair-{s}")).unwrap()).or_default() += 1;
        }
        assert_eq!(tally.len(), 9);
        for (a, c) in &tally {
            assert!((1700..=2300).contains(c), "{a:?} came up {c} times, expected near 2000");
        }
    }

    #[test]
    fn fairness_with_exclusions() {
        // Every giver's allowed receivers should appear, and no assignment
        // outside the counted set ever appears.
        let p = pool(&["a", "b", "c", "d", "e"], &[("a", "b"), ("b", "a")]);
        let mut tally: HashMap<Vec<usize>, u32> = HashMap::new();
        for s in 0..20_000 {
            *tally.entry(p.draw(&format!("x-{s}")).unwrap()).or_default() += 1;
        }
        assert_eq!(tally.len() as u128, p.total_assignments());
        let expected = 20_000.0 / tally.len() as f64;
        for c in tally.values() {
            assert!((*c as f64 - expected).abs() < expected * 0.35, "count {c} vs expected {expected:.0}");
        }
    }

    #[test]
    fn impossible_exclusions_named() {
        let p = pool(&["Ana", "Ben", "Cleo"], &[("Ana", "Ben"), ("Ana", "Cleo")]);
        assert!(matches!(p.draw("s"), Err(PoolError::Impossible(m)) if m.contains("Ana")));
        // Overlap case: Ana and Ben can both only give to Cleo.
        let q = pool(&["Ana", "Ben", "Cleo", "Dev"], &[("Ana", "Ben"), ("Ana", "Dev"), ("Ben", "Ana"), ("Ben", "Dev")]);
        assert!(matches!(q.draw("s"), Err(PoolError::Impossible(_))));
        assert_eq!(q.total_assignments(), 0);
    }

    #[test]
    fn duplicates_unknowns_and_sizes() {
        assert!(matches!(Pool::new(vec!["Ana".into(), " ana ".into()], &[]), Err(PoolError::Duplicate(_))));
        assert!(matches!(Pool::new(vec!["Ana  Lee".into(), "Ana Lee".into()], &[]), Err(PoolError::Duplicate(_))));
        assert!(Pool::new(vec!["Ana Lee".into(), "Ben Ray".into(), "Cleo".into()], &[("Ana  Lee".into(), "Ben  Ray".into())]).is_ok());
        assert!(matches!(
            Pool::new(vec!["Ana".into(), "Ben".into()], &[("Ana".into(), "Zed".into())]),
            Err(PoolError::UnknownExclusion(_))
        ));
        assert!(matches!(Pool::new(vec!["Ana".into()], &[]), Err(PoolError::TooFew)));
        let many: Vec<String> = (0..21).map(|i| format!("p{i}")).collect();
        assert!(matches!(Pool::new(many, &[]), Err(PoolError::TooMany(21))));
    }

    #[test]
    fn twenty_people_tight_exclusions_still_fast_and_valid() {
        let names: Vec<String> = (0..20).map(|i| format!("p{i}")).collect();
        // Each person excluded from the next five: retry-shuffling crawls here.
        let mut excl = Vec::new();
        for i in 0..20 {
            for k in 1..=5 {
                excl.push((format!("p{i}"), format!("p{}", (i + k) % 20)));
            }
        }
        let p = Pool::new(names, &excl).unwrap();
        check(&p, &p.draw("big").unwrap());
        assert!(p.total_assignments() > 0);
    }

    #[test]
    fn text_form() {
        let (seed, p) = parse("seed: winter\nAna ! Ben\nBen\nCleo ! Ana, Dev\nDev\n").unwrap();
        assert_eq!(seed, "winter");
        assert_eq!(p.names.len(), 4);
        check(&p, &p.draw(&seed).unwrap());
        assert!(parse("Ana\nAna\n").is_err());
    }

    #[test]
    fn cross_language_vector() {
        // The Python hosted agent must produce exactly this draw.
        let (seed, p) = parse("seed: winter-2026\nAna ! Ben\nBen ! Ana\nCleo\nDev ! Eve\nEve\nFay\n").unwrap();
        let d = p.draw(&seed).unwrap();
        let lines: Vec<String> = d.iter().enumerate().map(|(g, r)| format!("{} -> {}", p.names[g], p.names[*r])).collect();
        assert_eq!(p.total_assignments(), 140);
        assert_eq!(lines.join(" | "), "Ana -> Cleo | Ben -> Dev | Cleo -> Ana | Dev -> Ben | Eve -> Fay | Fay -> Eve");
        check(&p, &d);
    }

    #[test]
    fn chat_paste_and_bounds() {
        // Fenced, bulleted, capitalised seed: the shapes a chat paste takes.
        let (seed, p) = parse("```\nSeed: winter\n- Ana ! Ben\n* Ben\n- Cleo\n```\n").unwrap();
        assert_eq!(seed, "winter");
        assert_eq!(p.names, vec!["Ana", "Ben", "Cleo"]);
        check(&p, &p.draw(&seed).unwrap());
        for bad in ["seed: a\nseed: b\nAna\nBen", "seed:\nAna\nBen",
                    "Ana !\nBen\nCleo", "Ana ! Ben,,Cleo\nBen\nCleo\nDev", "Ana ! Ben,\nBen\nCleo", "Ana\u{202e}\nBen\nCleo", "Ana\u{7}\nBen", "# Ana\nBen\nCleo\nDev", "Lee, Ana\nLee\nAna\nDev ! Lee, Ana\nEve", "```Ana\nBen\nCleo\nDev",
                    "Ana\u{85}Ben\u{85}Cleo", "Ana\nAna\u{200b}\nBen", "Ana\u{200f}\nBen", "Ana\u{ad}\nBen"] {
            assert!(parse(bad).is_err(), "{bad:?}");
        }
        assert!(parse(&"x".repeat(10_001)).is_err());
        assert!(parse(&format!("{}\nBen", "a".repeat(81))).is_err());
        assert!(parse(&format!("seed: {}\nAna\nBen", "s".repeat(129))).is_err());
        // Names with spaces, case-insensitive exclusions, redundant and
        // self exclusions, CRLF, and the forced two-person draw.
        let (_, q) = parse("Ana Maria ! ana maria, Ben, Ben\r\nBen\r\nCleo\r\n").unwrap();
        check(&q, &q.draw("s").unwrap());
        let (t, d) = pool(&["Ana", "Ben"], &[]).draw_with_total("s").unwrap();
        assert_eq!((t, d), (1, vec![1, 0]));
        assert!(pool(&["Ana", "Ben"], &[("Ana", "Ben")]).draw("s").is_err());
        // The venue judge check sends a one-line example prompt; lone-CR
        // pastes read the same way. Both must equal the pinned vector.
        for form in ["seed: winter-2026; Ana ! Ben; Ben ! Ana; Cleo; Dev ! Eve; Eve; Fay",
                     "seed: winter-2026\rAna ! Ben\rBen ! Ana\rCleo\rDev ! Eve\rEve\rFay"] {
            let (seed, p) = parse(form).unwrap();
            assert_eq!(p.draw_with_total(&seed).unwrap(), (140, vec![2, 3, 0, 1, 5, 4]));
        }
    }

    #[test]
    fn python_parity_hostile() {
        // Plants 2026-12-16: each of these diverged from the Python copy
        // before this pass (63/102 shared-corpus agreement).
        let jose_c = "Jos\u{e9}";
        let jose_d = "Jose\u{301}";
        for bad in [
            format!("{jose_c}\n{jose_d}\nBen\nCleo"),
            "a\u{315}\u{300}\n\u{e0}\u{315}\nBen\nCleo".into(),
            "\u{1100}\u{1161}\n\u{ac00}\nBen\nCleo".into(),
            "a\u{344}\na\u{308}\u{301}\nBen\nCleo".into(),
            "Ana\u{2064}\nBen\nCleo".into(),
            "Ana\u{61c}\nBen\nCleo".into(),
            "Ana\u{206a}\nBen\nCleo".into(),
            "Ana\u{fff9}\nBen\nCleo".into(),
            "Ana\u{e0001}\nBen\nCleo".into(),
            "Ana\u{34f}\nBen\nCleo".into(),
            "Ana\u{2028}Ben\nCleo\nDev".into(),
            "Ana\u{2029}Ben\nCleo\nDev".into(),
            "seed: a\nseed : b\nAna\nBen".into(),
            "seed :\nAna\nBen".into(),
            "Ana -> Ben\nBen\nCleo\nDev".into(),
            "Ana->Ben\nBen\nCleo\nDev".into(),
            "Ana \u{2192} Ben\nBen\nCleo\nDev".into(),
        ] {
            assert!(parse(&bad).is_err(), "{bad:?}");
        }
        let (_, p) = parse(&format!("Ana ! {jose_d}\n{jose_c}\nBen\nCleo")).unwrap();
        assert_eq!(p.names[1], jose_c);
        assert_eq!(p.allowed[0] & (1 << 1), 0);
        for form in ["seed : winter-2026\nAna\nBen\nCleo",
                     "Seed\t: winter-2026\nAna\nBen\nCleo",
                     "SEED   \t : winter-2026\nAna\nBen\nCleo"] {
            let (seed, p) = parse(form).unwrap();
            assert_eq!(seed, "winter-2026");
            assert_eq!(p.names, vec!["Ana", "Ben", "Cleo"]);
        }
        // The seed itself is never normalised: replay keys stay byte-exact.
        let (seed, _) = parse(&format!("seed: {jose_d}-2026\nAna\nBen")).unwrap();
        assert_eq!(seed, format!("{jose_d}-2026"));
        // Narrowness: these stay people / distinct names, as in Python.
        let (_, p) = parse("Seeds: Ana\nBen\nCleo").unwrap();
        assert_eq!(p.names[0], "Seeds: Ana");
        let (_, p) = parse("seed\u{a0}: winter\nBen\nCleo").unwrap();
        assert_eq!(p.names[0], "seed : winter");
        assert!(parse("seed: s\nStra\u{df}e\nStrasse\nBen\nCleo").is_ok());
        assert!(parse("seed: s\nAna\u{fe0f}\nAna\nBen\nCleo").is_ok());
    }
}
