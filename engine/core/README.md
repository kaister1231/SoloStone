# Detached core check

This local engineering sample runs two synthetic choices through the session driver. It uses the three numeric rows in the test fixture. The library itself contains no offers. There is no game client, native board, historical provider or game catalog here.

In the exported directory, run the following commands from PowerShell.

    .\bin\numeric_session.exe
    .\bin\numeric_session.exe 2 0

The default run chooses slots 0 and 2 in successive sessions. At strength 3 against 6 the first seat finishes second. At 9 against 6 it finishes first. Specifying 2 and 0 reverses the outcomes. Slot 1 exceeds the budget. The program rejects it with exit code 1.

To rebuild, open the directory containing the core Cargo.toml with Rust 1.92 or newer.

    cargo test --offline --locked
    cargo run --offline --locked --release --example numeric_session

This check covers command dispatch, an automatic opposing action, settlement and publication of a numeric replay. The rules are intentionally synthetic. A successful run does not establish a full game or client rendering.

## Provenance

This is a subset of the local practice engine with a detached manifest and a command line example sharing the integration test fixture. Historical attribution and license files are retained in the export root. The inherited notice describes the upstream tree. It is not an inventory of binaries in this sample. The manifest retains AGPL-3.0-or-later.
