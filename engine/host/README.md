# Private session process

This test target links the local core, the compatibility adapter and the reviewed historical
provider in one process. The Windows executable accepts a verified external test input and
serves the eleven existing session operations over standard input and output. It has no
client renderer, game entry point, catalog generator, resource reader or downloader.
The native board still needs its existing host. This process is a development artifact.

The generic core owns session transactions and execution of registered control flow.
The historical provider supplies the game state, queries, mutations, downstream triggers and
unmigrated callbacks. The managed binding translates calls and checks the expected executable
digest. It does not supply game rules or establish permission to use third-party content.
See the [project notice](../../NOTICE) and [release boundaries](../RELEASE.md).

Use the existing private QA environment with its reviewed sources and offline build cache.
The scripts below run from this directory. Paths are supplied explicitly. Use the path to
the built executable for BINARY. Place all outputs in ignored, local scratch storage.

    python build_host.py --from-stage REFERENCE --output SCRATCH
    python test_host.py --binary BINARY --catalog LOCAL
    python test_channel.py BINARY LOCAL REPOSITORY
    python check_catalog_origin.py UPSTREAM LOCAL

The two test inputs for the origin check must already exist locally. It compares exact hashes,
metadata, record order and changed fields. It prints only counts and field names.
There is no fallback to an installed client's data, an environment variable or a network service.
Build inputs stay outside the source tree. No test here claims visual or native startup coverage.

The M26 launcher accepts only the original upstream file identified in
[section 9 of the project notice](../../NOTICE#L211). The user supplies the file locally.
The launcher does not download a catalog or run a generator.

The host accepts two exact fingerprints for local testing. One is the external upstream file
at the revision listed in the project notice. The other is the separate frozen QA fixture.
Both inputs remain external. The historical profile runs verbatim. For the upstream profile
only, the session process corrects two stale descriptions and a passive presentation tag in
memory. The rule already implements the active behavior in the historical provider. See the
[37.2 change](https://hearthstone.blizzard.com/en-us/news/24316976/) and the local compat module.
Neither input is rewritten. Two definitions differ between the
profiles, so smoke tests with one profile never substitute for comparisons against the other.
The existing comparison suite continues to require its original unmodified fixture.
