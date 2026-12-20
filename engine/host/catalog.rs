//! Input for the private, single-process host. No implicit path or environment lookup.
// The builder takes the length and digest from the reviewed QA fixture reader.
use sha2::{Digest, Sha256};
use std::{fs::File, io::Read, path::Path, sync::OnceLock};

pub const HAS_PROVIDER: bool = true;
static INPUT: OnceLock<String> = OnceLock::new();

// An optional independent profile. Its data never replaces the frozen QA baseline.
const UPSTREAM_LENGTH: usize = 1_754_150;
const UPSTREAM_SHA: &str = "7a02d10794cf80c56fa77b1dd235d49b892c8d3e31c2cf56887f696e2cf922a6";

fn fingerprint(size: usize) -> Option<&'static str> {
    match size {
        LENGTH => Some(DIGEST),
        UPSTREAM_LENGTH => Some(UPSTREAM_SHA),
        _ => None,
    }
}

pub fn install(input: impl Read) -> Result<(), &'static str> {
    let mut data = Vec::with_capacity(LENGTH);
    input
        .take(LENGTH.max(UPSTREAM_LENGTH) as u64 + 1)
        .read_to_end(&mut data)
        .map_err(|_| "catalog read error")?;
    let expected = fingerprint(data.len()).ok_or("unexpected catalog length")?;
    if format!("{:x}", Sha256::digest(&data)) != expected {
        return Err("unrecognized catalog");
    }
    let value = String::from_utf8(data).map_err(|_| "invalid catalog encoding")?;
    INPUT.set(value).map_err(|_| "catalog already set")
}

pub fn from_file(path: &Path) -> Result<(), &'static str> {
    #[cfg(windows)]
    if !matches!(path.components().next(), Some(std::path::Component::Prefix(p))
                 if matches!(p.kind(), std::path::Prefix::Disk(_)))
    {
        return Err("expected an absolute local file");
    }
    let info = path.symlink_metadata().map_err(|_| "catalog not found")?;
    if !path.is_absolute()
        || !info.is_file()
        || usize::try_from(info.len())
            .ok()
            .and_then(fingerprint)
            .is_none()
    {
        return Err("invalid catalog file");
    }
    install(File::open(path).map_err(|_| "catalog open error")?)
}

pub fn read_verified() -> Option<String> {
    INPUT.get().cloned()
}

pub fn upstream_input() -> bool {
    // Called only after both length and SHA-256 have been checked.
    INPUT.get().is_some_and(|s| s.len() == UPSTREAM_LENGTH)
}
