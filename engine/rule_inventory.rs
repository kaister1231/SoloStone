// The private counter calls only the registration function, never callbacks.
// A tagged pass returns typed sentinels in place of classified callbacks.
// Compare the registered keys and populated fields with an unchanged pass.
use crate::script::*;
use std::cell::Cell;
use std::collections::{HashMap, HashSet};
use std::sync::{LazyLock, Mutex};

thread_local! { static MARKERS: Cell<bool> = const { Cell::new(false) }; }
static TAGS: LazyLock<Mutex<HashMap<usize, i32>>> = LazyLock::new(Default::default);

macro_rules! marker {
    ($name:ident, $sig:ty, $mark:ident, $f:expr) => {
        pub(crate) fn $name<const $mark: i32>(original: $sig) -> $sig {
            if !MARKERS.get() {
                return original;
            }
            let tagged: $sig = $f;
            let old = TAGS.lock().unwrap().insert(tagged as usize, $mark);
            assert!(old.is_none() || old == Some($mark));
            tagged
        }
    };
}

/*MARKERS*/

fn row(s: &Script) -> Vec<Option<usize>> {
    vec![
        /*FIELDS*/
    ]
}

pub fn run() {
    let original = crate::content::all_scripts();
    MARKERS.set(true);
    let tagged = crate::content::all_scripts();
    let tags = TAGS.lock().unwrap();
    let mut keys = HashSet::new();
    let mut rows = Vec::new();
    assert_eq!(original.len(), tagged.len());
    for ((key, before), (other, after)) in original.into_iter().zip(tagged) {
        assert!(keys.insert(key) && key == other);
        let mut calls = Vec::new();
        for (i, (a, b)) in row(&before).into_iter().zip(row(&after)).enumerate() {
            assert_eq!(a.is_some(), b.is_some());
            if let Some(p) = b {
                let tag = tags.get(&p).copied().unwrap_or(0);
                assert_eq!(a == b, tag == 0);
                calls.push((i, tag));
            }
        }
        /*CATALOG_CHECKS*/
        rows.push(calls);
    }
    println!("{}", serde_json::to_string(&rows).unwrap());
}
