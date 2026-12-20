// Presentation only. The provider already owns the action, target legality and reward.
// The external document and the original QA input remain immutable.
fn correct_active_consume(cards: &mut [RawCard], normal: &str) {
    let mut seen = [false; 2];
    for row in cards {
        let golden = row.normal == normal;
        if row.id != normal && !golden {
            continue;
        }
        let index = usize::from(golden);
        assert!(!seen[index], "duplicate activation form");
        seen[index] = true;
        row.keywords.retain(|key| key != "TRIGGER_VISUAL");
        let (mult, gold) = if golden { (2, 6) } else { (1, 3) };
        row.text_zh = format!("发动（0）：吞食另一个友方随从。获得其属性值的{mult}倍和{gold}枚铸币。");
        row.text = format!("Activate (0): Consume a different friendly minion. Gain its stats ×{mult} and {gold} Gold.");
    }
    assert_eq!(seen, [true, true], "missing activation form");
}
