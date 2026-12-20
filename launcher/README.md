# M26 local catalog picker

This Windows front end is the catalog selection screen for an existing private test setup.
The source branch contains no playable package, session installer or card database.
The native board still needs the separately prepared offline host and session script.

## Choosing the file

1. Use an existing local copy of the pre-generated catalog from MCG-NJU/AutoTavern at
   revision *1c2086a997afde46d68c6c5992cab194ddcfce88* that you have permission to use.
2. Choose the AutoTavern project folder containing *crates*, or select
   *crates/taverngym/data/cards.json* directly. The picker can also suggest a local
   AutoTavern folder beside the EXE. Confirm your choice to start.
3. The launcher checks the original file against the SHA-256 in [NOTICE, section 9](../NOTICE#L211).
   A missing or mismatched file blocks startup. The session applies display corrections
   in memory and leaves the file unchanged.

The launcher does not download or generate the catalog. A game installation alone
does not supply the expected input. The separate regression fixture is for developer tests.

## Testing a prepared setup

With the Windows .NET Framework compiler and Python 3.11, run from the repository root.
Use only a session script you have reviewed. The build pins its digest and relative path.
Keep both files on the same drive and outside the source checkout.

    python launcher/build.py --script <trusted-local-session.py> --output <local-folder>\Launcher.exe
    <local-folder>\Launcher.exe --check <local-folder>\cards.json

The script must accept --check and --play with a local catalog path. The local test
backend verifies the host and external file and performs a handshake on --check.
The launcher requires explicit confirmation before --play. A digest binds the script
to the chosen build and does not establish trust in its origin.

FormCheck.cs exercises the picker off screen without starting the session.
Compile it together with Launcher.cs using FormCheck as the main class and the
System.Windows.Forms and System.Drawing references. Supply a scratch directory,
the verified upstream file and a mismatched local file, in that order.
Keep the resulting screenshot private as it may contain a local path.
