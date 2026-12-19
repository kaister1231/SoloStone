//! Standard ABI. No linked rules, runtime loader or catalog provider.
mod exports;

fn provider() -> Option<&'static dyn exports::Provider> {
    None
}
