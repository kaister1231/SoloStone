//! One v1 command followed by automatic work up to the next user decision.
//! The backend supplies predicates and mutations. The driver owns ordering.
use crate::{Command, Mode, Revision, Session, Step, Trace, TraceEvent};
use std::time::Instant;

const ADVANCE_LIMIT: usize = 24_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Watch {
    Grant,
    Recruit,
    End,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    Active,
    Finished,
    Invalid,
}

/// Callbacks can inspect the view but never choose a move. The guard must
/// detach action-local callbacks on rejection and unwinding as well as success.
pub trait Observer<V, A> {
    type Guard;
    type Decision;
    fn watch(&self, kind: Watch) -> Self::Guard;
    fn begin_bot(&self, view: &V, seat: usize) -> Self::Decision;
    fn selected(&self, view: &V, decision: &mut Self::Decision, action: A);
    fn end_bot(&mut self, view: &V, decision: Self::Decision) -> Option<()>;
    /// The offline frame probe opts in. The v1 policy path stays unrecorded.
    fn capture_policy_replay(&self) -> bool {
        false
    }
    fn replay(&mut self, view: &V) -> Option<()>;
}

/// Only the backend interprets actions, reads rules or knows the state layout.
pub trait Rules: Clone {
    type View;
    type Action: Copy;
    type Capture;
    const SEATS: usize;

    fn start(seed: u64, four: bool, flags: u8) -> Option<Self>;
    fn view(&self) -> &Self::View;
    fn status(&self) -> Status;
    fn ready(&self, seat: usize) -> bool;
    fn automatic(&mut self, seat: usize) -> bool;
    fn choose(&mut self, seat: usize) -> Self::Action;
    fn index(action: Self::Action) -> usize;
    fn legal(&mut self, seat: usize, index: usize) -> bool;
    fn play(&mut self, index: usize) -> Option<()>;
    fn apply_bot(&mut self, seat: usize, action: Self::Action) -> Option<()>;
    fn move_offer(&mut self, from: usize, to: usize) -> Option<()>;
    fn grant(&mut self, id: u32) -> Option<()>;
    fn reroll(&mut self, index: usize) -> Option<()>;

    /// Optional instrumentation on the authoritative mutation only.
    fn begin_effects(&mut self) {}
    fn finish_effects(&mut self, _emit: &mut dyn FnMut(crate::effect::Effect)) {}

    fn end_index() -> usize;
    fn prepare(&mut self, mode: Mode, record: bool) -> Self::Capture;
    fn settle(&mut self, capture: &Self::Capture, advanced: bool, step: &mut Step);
    fn release_replay(&mut self, capture: Self::Capture);
}

impl<P: Rules, R> Session<P, R> {
    /// For consumers acting on a previously inspected position. A duplicate
    /// request or stale menu cannot advance the session a second time.
    pub fn dispatch_at<T, O: Observer<P::View, P::Action>>(
        &mut self,
        expected: Revision,
        command: Command,
        observer: O,
        publish: impl FnOnce(&P::View, O, Step) -> Option<(T, R)>,
    ) -> Option<T> {
        if self.snapshot()?.revision != expected {
            return None;
        }
        self.dispatch(command, observer, publish)
    }

    pub fn dispatch<T, O: Observer<P::View, P::Action>>(
        &mut self,
        command: Command,
        mut observer: O,
        publish: impl FnOnce(&P::View, O, Step) -> Option<(T, R)>,
    ) -> Option<T> {
        let mode = self.mode();
        let native = mode == Mode::Lobby;
        self.commit(command, P::start, |next, mut step, trace| {
            // Resolve the policy exactly once on the transaction copy. Leave the
            // command stamp intact and record only a real end-turn action.
            let command = if command == Command::Policy
                && native
                && trace.enabled()
                && observer.capture_policy_replay()
            {
                if !next.ready(0) {
                    return None;
                }
                Command::Play(P::index(next.choose(0)))
            } else {
                command
            };
            let record = native && matches!(command, Command::Play(n) if n == P::end_index());
            let capture = next.prepare(mode, record);
            match command {
                Command::Start { .. } | Command::Read => {}
                Command::MoveOffer { from, to } => next.move_offer(from, to)?,
                Command::Grant(id) => {
                    let _guard = observer.watch(Watch::Grant);
                    mutation(next, trace, |p| p.grant(id))?;
                }
                Command::Reroll(index) => mutation(next, trace, |p| p.reroll(index))?,
                Command::Policy | Command::Play(_) => {
                    if !next.ready(0) {
                        return None;
                    }
                    let index = match command {
                        Command::Play(n) => n,
                        _ => P::index(next.choose(0)),
                    };
                    if !next.legal(0, index) {
                        return None;
                    }
                    let _guard = native
                        .then(|| observer.watch(if record { Watch::End } else { Watch::Recruit }));
                    mutation(next, trace, |p| p.play(index))?;
                }
            }
            let start = Instant::now();
            let advanced = !matches!(command, Command::MoveOffer { .. });
            if advanced {
                advance(next, &mut observer, ADVANCE_LIMIT, trace)?;
            }
            step.advance_ns = start.elapsed().as_nanos() as u64;
            next.settle(&capture, advanced, &mut step);
            trace.push(TraceEvent::Settled { advanced });
            if record {
                let start = Instant::now();
                observer.replay(next.view())?;
                step.replay_ns = start.elapsed().as_nanos() as u64;
                next.release_replay(capture);
                trace.push(TraceEvent::ReplayReady);
            }
            publish(next.view(), observer, step)
        })
    }
}

fn mutation<P: Rules, T>(next: &mut P, trace: &mut Trace, apply: impl FnOnce(&mut P) -> T) -> T {
    if !trace.enabled() {
        return apply(next);
    }
    next.begin_effects();
    let result = apply(next);
    next.finish_effects(&mut |event| match event {
        crate::effect::Effect::Buff(row) => trace.push(TraceEvent::Buff(row)),
        other => trace.push(TraceEvent::Effect(other)),
    });
    result
}

// The final-placement simulation has different stop conditions and runs on
// a separate copy. Only the live turn uses this bounded scheduler.
fn advance<P: Rules>(
    next: &mut P,
    observer: &mut impl Observer<P::View, P::Action>,
    limit: usize,
    trace: &mut Trace,
) -> Option<()> {
    for _ in 0..limit {
        match next.status() {
            Status::Invalid => return None,
            Status::Finished => return Some(()),
            Status::Active => {}
        }
        if next.ready(0) {
            if mutation(next, trace, |p| p.automatic(0)) {
                trace.push(TraceEvent::Automatic(0));
                continue;
            }
            return Some(());
        }
        let seat = (1..P::SEATS).find(|&seat| next.ready(seat))?;
        let mut decision = observer.begin_bot(next.view(), seat);
        let automatic = mutation(next, trace, |p| p.automatic(seat));
        if !automatic {
            let action = next.choose(seat);
            if !next.legal(seat, P::index(action)) {
                return None;
            }
            observer.selected(next.view(), &mut decision, action);
            mutation(next, trace, |p| p.apply_bot(seat, action))?;
        }
        observer.end_bot(next.view(), decision)?;
        trace.push(if automatic {
            TraceEvent::Automatic(seat)
        } else {
            TraceEvent::Bot(seat)
        });
    }
    None
}

#[cfg(test)]
#[path = "driver_tests.rs"]
mod tests;
