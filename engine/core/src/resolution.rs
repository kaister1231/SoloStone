//! Merge and choice rules operate on snapshot values. The provider owns entities and effects.

/// Preserve the greatest eligible progress value, including a negative value when all are negative.
pub fn carry_progress(values: impl IntoIterator<Item = i32>, below: Option<i32>) -> i32 {
    values
        .into_iter()
        .filter(|n| below.is_none_or(|limit| *n < limit))
        .max()
        .unwrap_or_default()
}

/// Ordered, zero-delimited slots. Input identifiers are encoded as one plus their dense index.
pub fn append_slot(current: i32, encoded: i32, width: u32) -> i32 {
    assert!((1..=15).contains(&width));
    let mask = (1_i32 << width) - 1;
    if current & mask == 0 {
        current | encoded
    } else if (current >> width) & mask == 0 {
        current | (encoded << width)
    } else {
        current
    }
}

pub fn combine_slots(initial: i32, parts: impl IntoIterator<Item = i32>, width: u32) -> i32 {
    assert!((1..=15).contains(&width));
    let mask = (1_i32 << width) - 1;
    let mut combined = initial;
    for part in parts {
        for shift in [0, width] {
            let entry = (part >> shift) & mask;
            if entry != 0 {
                combined = append_slot(combined, entry, width);
            }
        }
    }
    combined
}

/// Negative marks refer to an existing friendly source. Positive values belong to other effects.
pub fn marked_source(mark: i32) -> Option<u32> {
    (mark < 0).then(|| mark.unsigned_abs())
}

pub fn choose_form<I, M>(
    waiting: impl IntoIterator<Item = I>,
    minion: Option<M>,
    keep: bool,
) -> Option<(I, M, bool)> {
    Some((waiting.into_iter().next()?, minion?, keep))
}

/// Resolve the most recent outstanding choice for this source only.
pub fn pop_choice<K: Eq, T>(pending: &mut Vec<(K, T)>, key: &K) -> Option<T> {
    let position = pending.iter().rposition(|(source, _)| source == key)?;
    Some(pending.remove(position).1)
}

pub fn replacement_stats(base: i32, extra: (i32, i32)) -> (i32, i32) {
    (base.saturating_add(extra.0), base.saturating_add(extra.1))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn choices_and_merges_keep_order() {
        assert_eq!(carry_progress([35, 36], Some(35)), 0);
        assert_eq!(carry_progress([-1, 35, 34], Some(35)), 34);
        assert_eq!(carry_progress([-2, -5], None), -2);
        assert_eq!(combine_slots(0, [0, 4 << 15, 9, 10], 15), 4 | (9 << 15));
        assert_eq!(combine_slots(6, [3 | (9 << 15)], 15), 6 | (3 << 15));
        let mut pending = vec![(1, 2), (3, 4), (1, 6)];
        assert_eq!(pop_choice(&mut pending, &1), Some(6));
        assert_eq!(pop_choice(&mut pending, &2), None);
        assert_eq!(pending, vec![(1, 2), (3, 4)]);
        assert_eq!(choose_form([7, 8], Some(2), true), Some((7, 2, true)));
        assert_eq!(choose_form([7, 8], None::<u8>, false), None);
        assert_eq!(replacement_stats(30, (i32::MAX, -9)), (i32::MAX, 21));
    }
}
