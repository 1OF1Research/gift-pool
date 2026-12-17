//! NFC and the Unicode format (Cf) category, matched to the Python
//! hosted agent's `unicodedata` (tables in unicode_tables.rs, pinned
//! version there). Rust std has neither; a dependency could drift to a
//! different Unicode version than the agent, so the tables are derived
//! from the agent's own data. Hangul is algorithmic, as in UAX #15.

use crate::unicode_tables::{
    CANONICAL_DECOMP, CASED_RANGES, CASE_IGNORABLE_RANGES, COMBINING, COMPOSE, FORMAT_RANGES,
    LOWER,
};

const S_BASE: u32 = 0xAC00;
const L_BASE: u32 = 0x1100;
const V_BASE: u32 = 0x1161;
const T_BASE: u32 = 0x11A7;
const L_COUNT: u32 = 19;
const V_COUNT: u32 = 21;
const T_COUNT: u32 = 28;
const N_COUNT: u32 = V_COUNT * T_COUNT;
const S_COUNT: u32 = L_COUNT * N_COUNT;

fn in_ranges(ranges: &[(u32, u32)], c: u32) -> bool {
    ranges
        .binary_search_by(|&(lo, hi)| {
            if c < lo { std::cmp::Ordering::Greater }
            else if c > hi { std::cmp::Ordering::Less }
            else { std::cmp::Ordering::Equal }
        })
        .is_ok()
}

pub fn is_format(c: char) -> bool {
    in_ranges(FORMAT_RANGES, c as u32)
}

/// Python str.lower() at the pinned Unicode version, final sigma
/// included. Rust std lowercase is newer and merges characters the
/// agent keeps distinct, so identity keys must not use it.
pub fn lower(text: &str) -> String {
    let chars: Vec<u32> = text.chars().map(|c| c as u32).collect();
    let cased_near = |mut i: isize, step: isize| {
        while (0..chars.len() as isize).contains(&i) {
            let c = chars[i as usize];
            if in_ranges(CASED_RANGES, c) {
                return true;
            }
            if !in_ranges(CASE_IGNORABLE_RANGES, c) {
                return false;
            }
            i += step;
        }
        false
    };
    let mut out = Vec::new();
    for (i, &c) in chars.iter().enumerate() {
        if c == 0x3A3 {
            let final_sigma =
                cased_near(i as isize - 1, -1) && !cased_near(i as isize + 1, 1);
            out.push(if final_sigma { 0x3C2 } else { 0x3C3 });
        } else if let Ok(j) = LOWER.binary_search_by_key(&c, |&(k, _)| k) {
            out.extend_from_slice(LOWER[j].1);
        } else {
            out.push(c);
        }
    }
    out.iter().filter_map(|&c| char::from_u32(c)).collect()
}

fn combining_class(c: u32) -> u8 {
    COMBINING.binary_search_by_key(&c, |&(k, _)| k).map(|i| COMBINING[i].1).unwrap_or(0)
}

fn decompose(c: u32, out: &mut Vec<u32>) {
    if (S_BASE..S_BASE + S_COUNT).contains(&c) {
        let s = c - S_BASE;
        out.push(L_BASE + s / N_COUNT);
        out.push(V_BASE + (s % N_COUNT) / T_COUNT);
        if s % T_COUNT != 0 {
            out.push(T_BASE + s % T_COUNT);
        }
    } else if let Ok(i) = CANONICAL_DECOMP.binary_search_by_key(&c, |&(k, _)| k) {
        for &p in CANONICAL_DECOMP[i].1 {
            decompose(p, out);
        }
    } else {
        out.push(c);
    }
}

fn composite(a: u32, b: u32) -> Option<u32> {
    if (L_BASE..L_BASE + L_COUNT).contains(&a) && (V_BASE..V_BASE + V_COUNT).contains(&b) {
        return Some(S_BASE + ((a - L_BASE) * V_COUNT + (b - V_BASE)) * T_COUNT);
    }
    if (S_BASE..S_BASE + S_COUNT).contains(&a)
        && (a - S_BASE) % T_COUNT == 0
        && (T_BASE + 1..T_BASE + T_COUNT).contains(&b)
    {
        return Some(a + (b - T_BASE));
    }
    COMPOSE
        .binary_search_by_key(&(a, b), |&(x, y, _)| (x, y))
        .ok()
        .map(|i| COMPOSE[i].2)
}

pub fn nfc(text: &str) -> String {
    let mut chars = Vec::new();
    for c in text.chars() {
        decompose(c as u32, &mut chars);
    }
    // Canonical ordering: stable, non-starters by combining class.
    for i in 1..chars.len() {
        let cc = combining_class(chars[i]);
        if cc == 0 {
            continue;
        }
        let mut j = i;
        while j > 0 && combining_class(chars[j - 1]) > cc {
            chars.swap(j - 1, j);
            j -= 1;
        }
    }
    // Canonical composition, with the blocked-character rule.
    let mut out: Vec<u32> = Vec::new();
    let mut starter: Option<usize> = None;
    let mut last_cc = 0u8;
    for c in chars {
        let cc = combining_class(c);
        if let Some(s) = starter {
            if last_cc < cc || last_cc == 0 {
                if let Some(joined) = composite(out[s], c) {
                    out[s] = joined;
                    continue;
                }
            }
        }
        if cc == 0 {
            starter = Some(out.len());
        }
        last_cc = cc;
        out.push(c);
    }
    out.iter().filter_map(|&c| char::from_u32(c)).collect()
}
