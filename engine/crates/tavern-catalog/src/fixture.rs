use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::Read;
use std::path::Path;

const LENGTH: usize = 1_912_576;
const DIGEST: &str = "01e6574ba69dbb75f5d2a1ce767dbe5c4fc71dcc19f39fc321853975a490aac0";

fn load(path: &Path) -> Option<String> {
    if !path.is_absolute() || !path.file_name()?.to_str()?.eq_ignore_ascii_case("cards.json") {
        return None;
    }
    #[cfg(windows)]
    {
        use std::path::{Component, Prefix};
        let Some(Component::Prefix(prefix)) = path.components().next() else {
            return None;
        };
        if !matches!(prefix.kind(), Prefix::Disk(_)) {
            return None;
        }
    }
    let info = path.symlink_metadata().ok()?;
    if !info.is_file() || info.len() != LENGTH as u64 {
        return None;
    }
    let mut data = Vec::with_capacity(LENGTH);
    File::open(path)
        .ok()?
        .take(LENGTH as u64 + 1)
        .read_to_end(&mut data)
        .ok()?;
    if data.len() != LENGTH || format!("{:x}", Sha256::digest(&data)) != DIGEST {
        return None;
    }
    String::from_utf8(data).ok()
}

/// Only the known fixture is accepted. Do not log paths or reader errors.
pub fn read_verified() -> Option<String> {
    let file = std::env::var_os("SOLOSTONE_TAVERN_TEST_CATALOG")?;
    load(Path::new(&file))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_implicit_search() {
        assert!(load(Path::new("cards.json")).is_none());
        assert!(load(Path::new("../data/cards.json")).is_none());
    }
}
