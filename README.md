# Independent DeckCraft MCP adapter

This unpublished `0.1.0.dev0` candidate controls one owned DeckCraft headless
session through the official MCP SDK and public DCC-MCP Core APIs. Its module,
CLI, Skill and adapter entry point are independent; it has no Craft or sibling
adapter runtime dependency and introduces no aggregate runtime or shared SDK.

## Install and enable the standard CLI

Use the official `dccmcp` command-line tool as the standard installation and
activation path. `dcc-mcp-cli` is a compatibility alias installed beside it.
Install or update the CLI from the official project; inspect the installer
before running it.

```sh
curl -fL https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.sh -o install-cli.sh
cat install-cli.sh
sh ./install-cli.sh
dccmcp update
```

On Windows, use `scripts/install-cli.ps1` from the same repository or
`winget install --id DccMcp.DccMcpCli --exact`. On macOS, use the maintained
formula with `brew tap dcc-mcp/tap && brew install dccmcp`.

For a published adapter package, use the official CLI control plane to discover
MCP endpoints or call tools. This candidate has no published adapter package
yet, so these commands verify CLI readiness rather than claiming that DeckCraft
is installed or native-qualified:

```sh
dccmcp --version
dccmcp mcp initialize --url http://127.0.0.1:9765/mcp
dccmcp mcp tools list --url http://127.0.0.1:9765/mcp
```

Use `dccmcp` for standard installation and activation. The following candidate
entry points belong only to this unpublished review slice:

```sh
dcc-mcp-deckcraft info
dcc-mcp-deckcraft doctor --cli /approved/path/deckcraft-cli
dcc-mcp-deckcraft serve --cli /approved/path/deckcraft-cli --workspace /owned/output
```

The planned host adapter must declare `dcc-mcp-core>=0.22.2`. This
documentation-only branch adds no dependency manifest, changes no Python
runtime requirement, and does not remove Python 3.7 compatibility.

## Qualification boundary

Reuse the approved shared DCC-MCP Runtime. Doctor checks filesystem locations
only. Explicit/env/PATH/optional bounded Launcher hints do not prove executable
provenance or a live desktop connection. Serve owns `deckcraft-cli mcp` with
explicit automation read/write roots; no connect, auto-attach or sample fallback
is selected. Core owns service identity, loopback HTTP, readiness and lifecycle.
An official SDK handshake with the expected product precedes readiness.

The reviewed surface creates original blank/titleOnly slides, bounded original
text/shapes and operator-staged PNG pictures; it saves/reopens self-contained
`.deckcraft`/PPTX and exports one slide to PNG/PDF. Live schemas validate the
admitted operations without granting generic commands, scripts, UI or inline
media execution. Input packages reject external links, macros, embedded apps,
ZIP links/traversal/encryption, unbounded inflated data and unreviewed media.
PNG admission is a bounded RGB8/RGBA8 structural contract, not color management.

Product operations serialize preflight, native execution and publication.
Snapshots read bounded regular files with no-follow/nonblocking descriptors;
output container/signature checks precede create-new publication of those exact
bytes. PDF envelope checks are not full semantic PDF validation. Native errors
remain explicit; timeout/EOF/uncertain publication revokes reuse without replay.
POSIX descriptor semantics are required for staging/mutation; Windows mutation
fails closed. Official roots and these safeguards are not an OS sandbox.

The qualification target remains audited official DeckCraft v0.11.1; exact
source/license/archive/CLI receipts and the original acceptance contract are
documented separately. Latest observed upstream is not silently substituted.
The new independent package must earn its own exact-source Linux CI result;
Craft a118abb's original70checks/19Deck+4Pdf results are historical provenance.
The unchanged Vector PNG is reused without starting VectorCraft again.

Unit tests exercise actual Core/SDK with explicit synthetic peers. Genuine
native/PPTX save/fresh reopen, geometry/media, PNG/PDF and PdfCraft consumption
are separate headless Linux acceptance. GUI, Windows native edits, Gateway
registration, all-version/PowerPoint binary compatibility, font equivalence,
ICC/OCIO and package publication are not established by these unit tests.

Before any future Runtime installation, its owner selects exactly one provider
of the `deckcraft` entry point. Frozen Craft provides the same product ID;
this source does not silently coinstall/uninstall it, stop services or migrate
shared profiles. Public Core/Skills/AssetSync are reused instead of duplicated.

Adapter code and original acceptance geometry are MIT; source reuse attribution
is in NOTICE. Official runtime licenses, third-party/fonts/media and ArtCraft
marks retain their own terms. No application or font is bundled. There is no
release workflow, publisher, credential, tag, merge, upload or visibility change.
The open implementation pull request carries the dependency manifest, Skill
manifest and native CI; this documentation branch leaves that work untouched.
