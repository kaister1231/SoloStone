//! Compare the prepared tables with an independent read of the pinned input.
//! No text, identifiers or examples leave the test process on failure.
use taverngym::{
    cards::{CardKind, CardLabels, db},
    content::{hero_power_for, hero_power_unlock_tier},
    script::script,
    types::Mech,
};

#[test]
fn labels_fall_back_per_field() {
    let mut labels = CardLabels {
        name: "default".into(),
        name_zh: String::new(),
        text: "body".into(),
        text_zh: "other".into(),
    };
    assert_eq!(labels.localized_name(), "default");
    assert_eq!(labels.localized_text(), "other");
    labels.name_zh = "local".into();
    labels.text_zh.clear();
    assert_eq!(labels.localized_name(), "local");
    assert_eq!(labels.localized_text(), "body");
}

#[test]
fn every_row_preserves_labels_activation_and_power_resolution() {
    let input = tavern_catalog::read_verified().unwrap();
    let table: serde_json::Value = serde_json::from_str(&input).unwrap();
    let rows = table["cards"].as_array().unwrap();
    assert_eq!(rows.len(), 3983);
    // The preview only appends rows. Keep checking all original indices and labels.
    let extra = if db().find("BG37_052").is_some() { 48 } else { 0 };
    assert_eq!(db().len(), rows.len() + extra);
    let powers: Vec<_> = rows
        .iter()
        .enumerate()
        .filter(|(_, row)| row["kind"] == "hero_power")
        .collect();
    let mut linked = 0;
    let mut activated = 0;
    let mut gated = 0;
    for (i, (d, row)) in db().iter().zip(rows).enumerate() {
        assert_eq!(d.cid.idx(), i);
        assert!(row["id"] == d.id, "index drift at {i}");
        let view = d.display();
        assert!(
            row["name"] == view.name
                && row["name_zh"] == view.name_zh
                && row["text"] == view.text
                && row["text_zh"] == view.text_zh,
            "label drift at {i}"
        );
        let text = row["text"].as_str().unwrap();
        let active = text.contains("Activate (");
        assert_eq!(d.mech.has(Mech::ACTIVATE), active, "activation at {i}");
        activated += usize::from(active);

        let tier = if row["kind"] == "hero_power" {
            assert_eq!(d.kind, CardKind::HeroPower);
            text.split_once("Unlocks at Tier")
                .and_then(|(_, end)| end.trim_start().split(|c: char| !c.is_ascii_digit()).next())
                .and_then(|s| s.parse::<u32>().ok())
                .unwrap_or_default() as u8
        } else {
            0
        };
        assert_eq!(hero_power_unlock_tier(d.cid), tier, "unlock at {i}");
        gated += usize::from(tier > 0);

        // Resolve via the original linear lookup, independently of the new index.
        let name = text.split('\'').nth(1).unwrap_or_default();
        let mut candidates = powers.iter().filter_map(|(index, power)| {
            power["name"]
                .as_str()
                .unwrap()
                .eq_ignore_ascii_case(name)
                .then_some(*index)
        });
        let expected = candidates.next().map(|first| {
            std::iter::once(first)
                .chain(candidates)
                .find(|&index| {
                    script(db().find(rows[index]["id"].as_str().unwrap()).unwrap()).is_some()
                })
                .unwrap_or(first)
        });
        assert_eq!(
            hero_power_for(d.cid).map(|id| id.idx()),
            expected,
            "link at {i}"
        );
        linked += usize::from(expected.is_some());
    }
    assert!(linked > 0 && activated > 0 && gated > 0);
}
