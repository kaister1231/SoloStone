fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        // PE timestamps must not change the bytes of an otherwise identical build.
        match std::env::var("CARGO_CFG_TARGET_ENV").as_deref() {
            Ok("gnu") => println!("cargo:rustc-link-arg-cdylib=-Wl,--no-insert-timestamp"),
            Ok("msvc") => println!("cargo:rustc-link-arg-cdylib=/Brepro"),
            _ => (),
        }
    }
}
