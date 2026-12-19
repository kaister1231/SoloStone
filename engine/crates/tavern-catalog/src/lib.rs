//! Private compatibility input. No client lookup, downloads or fallback.
//! The host explicitly selects an existing QA fixture for this process.

/// Private workspace only. Require explicit opt-in even inside this build.
pub const HAS_PROVIDER: bool = cfg!(feature = "qa-fixture");

// The standard workspace has no dependency on this crate.
#[cfg(not(feature = "qa-fixture"))]
pub fn read_verified() -> Option<String> {
    None
}

#[cfg(feature = "qa-fixture")]
mod fixture;
#[cfg(feature = "qa-fixture")]
pub use fixture::read_verified;
