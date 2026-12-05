---
name: deckcraft-core
description: Create, inspect, save, reopen and export a bounded headless DeckCraft presentation through its official MCP engine.
compatibility: Python 3.10+; official MCP SDK; approved shared DCC-MCP Runtime
metadata:
  dcc-mcp:
    dcc: deckcraft
    version: "0.1.0.dev0"
    tools: tools.yaml
    layer: application
    requires_in_process: true
---

# DeckCraft native presentation workflow

Load this Skill in the selected standalone DeckCraft service. The service owns
one explicit headless native session and its private workspace; it never binds
a desktop editor. Native initialization and live schemas are required before
readiness. Discover and describe tools before calling them.

Use `native_tools`, `native_describe`, then `native_call` with `{name,arguments}`.
Only the reviewed presentation operations are callable. UI, generic commands,
inline media data, scripts and arbitrary filesystem paths are outside this
candidate. Discovery of another upstream tool does not permit its execution.

Input media or saved decks are staged by the operator's `input_paths` mapping.
Calls use logical basenames: `insert_picture` supports staged PNG;
`open_presentation` supports staged `.deckcraft`/`.pptx`; `save_presentation`
publishes a new `.deckcraft` or `.pptx`. Single-slide PNG/PDF exports publish a
new artifact with a size and SHA-256 receipt. Paths never overwrite an output.
Publication and input staging fail closed without POSIX descriptor-relative
no-follow support. Official roots are not an OS sandbox; keep workspaces private.

A fresh native session is required for a genuine saved-file reopen test.
Distinguish native JSON retention from PPTX interoperability and from rendered
appearance. Record text/media, slide geometry and output readback; do not infer
full PowerPoint compatibility, GUI state, typography equivalence or ICC/OCIO.

If a native response is incomplete or output publication fails after a native
write, the outcome is unknown. Preserve artifacts, stop the workflow, and inspect
before any further edits. The adapter never replays the operation automatically.
