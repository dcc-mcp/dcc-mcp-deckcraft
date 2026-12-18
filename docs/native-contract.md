# Independent native DeckCraft qualification contract

This is an original interoperability acceptance example, not a promotional deck,
GUI acceptance or blanket PowerPoint/color compatibility. The independent package
must qualify on its own exact Git commit; frozen Craft evidence is historical.
`docs/runtime-qualification.json` fixes official DeckCraft v0.11.1 at source
`9ec39267931c0163dd5648c879043edcb9603cb8` and all archive/checksum/CLI/license hashes.
Fresh `gh` source/release metadata matches those pins. The CLI hash originates in
the previous audit and must be checked again by this package's Linux CI.

## Preserved original content and oracles

The fixture is the already-qualified original VectorCraft RGB PNG, 320x200,
2431 bytes, SHA-256 `a3c7da85594ac1b08d0b2b7a94fa882e1c69a18e58d2d59cd8d332441dab2d25`.
Its MIT provenance accompanies the bytes. VectorCraft is not rerun. Core AssetSync
publishes revision 1, rejects a stale expected revision without changing head and
materializes exactly the same PNG into an owned consumer root. The manifest must
contain no process-local source/destination paths.

A 960x540pt slide contains the original title `DCC-MCP native asset handoff`,
a text box at (64,48,832,72), size 36/color #122033; the PNG at (64,180,320,200);
and a #2478e5 rectangular accent at (64,470,832,12). Exactly one slide and three
shapes must survive. The original 9 create/save calls write `.deckcraft` and
`.pptx`. Each format is opened in a separate fresh session, inspected and exported
to PNG at scale 1 and PDF at 72dpi with searchable text: 5 calls per reopen,
19 DeckCraft calls total. Reopening leaves saved source bytes unchanged.

`deckcraft_case_oracles.py` is byte-identical to frozen Craft's independent
oracle (SHA-256 `e75dd9f1b5c3141fa371895d7ba9c1ec6b94b17e327ca5594ae6bdaaf5a1b53f`).
No limit or tolerance was relaxed. It bounds ZIP/XML/PDF bytes, rejects unsafe
paths and external XML/OPC targets, verifies native and PPTX embedded PNG SHA,
OOXML dimensions at 12700 EMU/pt and exact picture geometry. The exported PNG is
960x540, RGB/RGBA and opaque. Original interior sample points (72,188), (224,280),
(144,350), (80,474) retain their original maximum per-channel error of 2.
The PDF has exactly one unencrypted 960x540pt page, no rotation and the searchable
original title. Font raster identity, ICC/OCIO, print conformance, animation,
generic scripts/plugins and all-format compatibility remain unverified.

## Actual independent PdfCraft consumer

The consumer adapter checkout is pinned to
`63e2cbd35c5b25a3b79b3fdedfcbd84c0c64fe5d` (v0.3.2, Core `>=0.22.2,<0.23.0`);
official PdfCraft 0.13.0 CLI SHA is
`2283260fc06a2cadc32c2836fcdd29ed2996418ab3c03291e01a3d20328d157e`.
Its real Core MCP Skill executes four native steps: doc_open, doc_info,
page_render (page 1/72dpi), doc_close. It must report one page; the preview bytes
must match the publication receipt, pass the unchanged DeckCraft PNG oracle,
and leave the exported PDF unchanged. Missing consumer input is not acceptance.

## Route and evidence

The test uses public Core lifecycle/AssetSync APIs and the packaged independent
`dcc_mcp_deckcraft.DeckCraftMcpServer`. Core `load_skill` and live paginated
`tools/list` choose exactly one bare or `__suffix` action name. Missing or
ambiguous names fail; no guessed slug or private metadata API is used. The
product-local test HTTP client bounds response/catalog sizes and matches SSE
responses by request ID, without retrying a native operation. Every attempt,
raw response and parsed response is recorded before assertions. Primary failures
are preserved independently of cleanup failures; failed reports remain false.

`case_source` names `dcc-mcp/dcc-mcp-deckcraft`, the mandatory exact adapter
commit, script hash and installed package versions. `official_runtime_target`
is separate. The parent supplies the new CI head explicitly. Local fixture tests
are not native qualification. No local vendor, GUI, browser, runtime install,
shared profile, publisher, tag, release, account or package upload is performed.
Root controls the opt-in Linux x86_64 qualification job.

Run in an isolated Linux CI checkout with the independent wheel and test extras:

```sh
python scripts/fetch_qualification_runtime.py --output runtime/deckcraft
python scripts/native_acceptance.py \
  --deckcraft-cli runtime/deckcraft/deckcraft-cli \
  --deckcraft-provenance runtime/deckcraft/provenance.json \
  --pdfcraft-cli runtime/pdfcraft/pdfcraft-cli-0.13.0-linux-x86_64/pdfcraft-cli \
  --pdfcraft-source pdfcraft-proof \
  --source-image tests/fixtures/vectorcraft-qualified/reopened.png \
  --adapter-source-commit "$GITHUB_SHA" \
  --output evidence/native-deckcraft
```

The PdfCraft binary's actual extraction path is operator supplied; its bytes
are pinned independently. The qualification fetcher downloads only the fixed
release in CI, verifies the exact source licenses, archive size/SHA and sums SHA,
then extracts one regular hash-pinned CLI create-new/no-follow. It never starts
that CLI or the GUI. Separate licensing of upstream fonts/components and marks
still applies; no official binary/font is bundled in this wheel.
