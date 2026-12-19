use super::*;
use std::iter::empty;

fn deal(rows: &mut [Vec<u16>]) -> Option<Reserves<u16>> {
    Reserves::deal(&mut rows.iter_mut().collect::<Vec<_>>())
}

#[test]
fn later_visible_ids_and_duplicate_tails_never_become_reserves() {
    let mut rows = [
        vec![1, 2, 3, 4, 22, 51],
        vec![11, 12, 13, 14, 51, 52],
        vec![21, 22, 23, 24, 53, 54],
    ];
    let mut reserves = deal(&mut rows).unwrap();
    assert_eq!(
        rows,
        [vec![1, 2, 3, 4], vec![11, 12, 13, 14], vec![21, 22, 23, 24]]
    );
    let (home, rivals) = rows.split_first_mut().unwrap();
    for i in [3, 1, 0, 2] {
        let mut expected = home.clone();
        expected[i] = 51 + i as u16;
        reserves
            .reroll(i, home, rivals.iter().map(Vec::as_slice))
            .unwrap();
        assert_eq!(*home, expected);
        assert_eq!(reserves.reroll(i, home, empty()), None);
        assert_eq!(*home, expected);
    }
    assert_eq!(reserves, Reserves::empty());
}

#[test]
fn incomplete_deals_leave_every_row_untouched() {
    for bad in [
        vec![],
        vec![11, 12, 13, 14, 15],
        vec![11, 12, 13, 14, 15, 16, 17],
        vec![11, 12, 13, 14, 15, 5],
    ] {
        let mut rows = [vec![1, 2, 3, 4, 5, 6], bad];
        let before = rows.clone();
        assert_eq!(deal(&mut rows), None);
        assert_eq!(rows, before);
    }
    assert_eq!(deal(&mut []), None);
}

#[test]
fn collisions_and_bad_indexes_do_not_spend_the_slot() {
    let mut rows = [vec![1, 2, 3, 4, 5, 6], vec![11, 12, 13, 14, 15, 16]];
    let mut reserves = deal(&mut rows).unwrap();
    let before = reserves.clone();
    let mut home = [1, 2, 3, 4];
    assert_eq!(reserves.reroll(0, &mut home, [&[5][..]].into_iter()), None);
    assert_eq!(reserves.reroll(2, &mut [1, 15, 3, 4], empty()), None);
    assert_eq!(reserves.reroll(3, &mut home[..2], empty()), None);
    assert_eq!(reserves.reroll(usize::MAX, &mut home, empty()), None);
    assert_eq!(home, [1, 2, 3, 4]);
    assert_eq!(reserves, before);
    reserves.reroll(0, &mut home, empty()).unwrap();
    assert_eq!(home, [5, 2, 3, 4]);
}

#[test]
fn moving_a_slot_preserves_attachments_and_relative_order() {
    // A repeated item type cannot identify a slot. Compare the instance
    // and its attached data as well as the order of all bystanders.
    for n in 1..=SHOP_STRIDE {
        let original: Vec<_> = (0..n).map(|i| (i % 2, i, vec![i + 3, 19 - i])).collect();
        for from in 0..n {
            for to in 0..n {
                let mut expected = original.clone();
                let item = expected.remove(from);
                expected.insert(to, item);
                let mut actual = original.clone();
                move_offer(&mut actual, from, to).unwrap();
                assert_eq!(actual, expected);
                move_offer(&mut actual, to, from).unwrap();
                assert_eq!(actual, original);
            }
        }
    }
}

#[test]
fn unrepresentable_shop_moves_never_mutate_a_row() {
    for n in 0..=SHOP_STRIDE + 1 {
        let before: Vec<_> = (0..n).collect();
        let mut row = before.clone();
        for (from, to) in [(n, 0), (0, n), (usize::MAX, usize::MAX)] {
            assert_eq!(move_offer(&mut row, from, to), None);
        }
        if n > SHOP_STRIDE {
            assert_eq!(move_offer(&mut row, 0, 1), None);
        }
        assert_eq!(row, before);
    }
}
