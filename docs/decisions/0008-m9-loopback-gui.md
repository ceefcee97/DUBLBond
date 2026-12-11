# Serve the compiled GUI on loopback and isolate generation

## Decision

Run a single FastAPI process on a previously bound 127.0.0.1 socket. Serve the compiled React and Ketcher Standalone assets from inside the Python wheel. Use an exact Host check, a per-launch header credential supplied by the bootstrap page, a same-origin check for changes, and a restrictive content policy. Local Indigo WASM requires `wasm-unsafe-eval`. Inline styles support the editor's positioning and viewer sizing.

Use one spawn-context worker for generation. Transfer input bytes and validated core configuration snapshots to the child. The worker reports counted evaluations and returns a validated project archive to the parent. The process boundary allows forced cleanup if cooperative cancellation stalls and keeps GUI imports outside the core. Save the last project archive under a managed file name for recovery.

## Consequences

The precompiled frontend increases wheel size by about nine MiB. Ketcher loads on demand, so the drawing workspace avoids its full parse cost at startup. A browser restart can reopen a recovery snapshot, and a refresh of the current browser session can resume polling its job. Cross-platform release confidence still requires native CI.
