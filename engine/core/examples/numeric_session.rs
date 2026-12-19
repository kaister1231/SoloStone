//! Run the two-seat synthetic fixture. Each argument selects the shop slot
//! for a fresh session round. With no arguments, replay both test openings.
include!("../tests/support/numeric_fixture.rs");

fn run(lobby: &mut Lobby, slot: usize) -> Result<(), &'static str> {
    let start = Command::Start {
        seed: 6,
        four: true,
        flags: 0,
    };
    submit(lobby, start).ok_or("opening failed")?;
    let picks = lobby.target_slots(RECRUIT).ok_or("missing offers")?;
    let Some(&(choice, _)) = picks
        .iter()
        .find(|(_, target)| *target == tavern_core::query::Target::Shop(slot))
    else {
        return Err("unavailable slot");
    };
    submit(lobby, Play(RECRUIT)).ok_or("selection failed")?;
    submit(lobby, Play(Fixture::choice_index(choice))).ok_or("choice rejected")?;
    submit(lobby, Play(END)).ok_or("settlement failed")?;
    let snapshot = lobby.snapshot().ok_or("missing publication")?;
    let places = snapshot.position.places.ok_or("missing results")?;
    let replay = snapshot.published.records.replay.ok_or("missing replay")?;
    let events = snapshot.events.ok_or("missing events")?;
    println!(
        "game={} slot={slot} credits={} strengths={:?} places={places:?} replay={replay:?} events={events:?}",
        snapshot.revision.game(),
        snapshot.position.credits,
        snapshot.position.strengths,
    );
    Ok(())
}

fn main() -> Result<(), &'static str> {
    let mut lobby = Lobby::new(Mode::Lobby);
    lobby.set_tracing(true);
    let mut arguments = std::env::args_os().skip(1).peekable();
    if arguments.peek().is_none() {
        run(&mut lobby, 0)?;
        return run(&mut lobby, 2);
    }
    for arg in arguments {
        let slot = arg
            .to_str()
            .and_then(|s| s.parse::<usize>().ok())
            .ok_or("expected a numeric shop slot")?;
        run(&mut lobby, slot)?;
    }
    Ok(())
}
