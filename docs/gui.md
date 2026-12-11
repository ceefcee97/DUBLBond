# Local graphical application

Install the GUI extra from a wheel that includes the compiled assets, then launch the application. Use a supported Python 3.12 or 3.13 interpreter.

```sh
pip install "dist/dublbond-0.1.0.dev0-py3-none-any.whl[gui]"
dublbond gui
```

A local browser opens automatically. For a terminal-only launch, use `dublbond gui --no-browser` and open the printed URL. The process binds to an available port on 127.0.0.1. Press Ctrl+C in the terminal to stop the server.

1. Upload an SVG, PNG, or JPEG, or open the butterfly drawing. The reference project opens the generated butterfly without running another search.
2. Preview the traced paths or inspect the source, foreground, or skeleton. Expand **Advanced settings** for tracing and search controls. **Configuration JSON** accepts the same settings as the CLI and lets you save or reuse them.
3. Generate candidates. Progress reports counted trials, and cancellation preserves partial validated results when available.
4. Sort, filter, favorite, or compare candidates. The viewer supports artistic and conventional coordinates, hydrogen and aromatic display, a source overlay, and a distance error map.
5. Use **Save view settings** to store the display style in the project. **Save project** downloads an archive for reopening. A recovery snapshot is also kept in the local data directory.
6. Download one candidate, or select several in the gallery and download the run ZIP. The ZIP includes an export manifest with the outcome of each file. When an artistic MOL, SDF, or CXSMILES export changes identity, the single-candidate export offers a verified conventional alternative.

In **Fragment editor**, draw or import a structure, select one to six attachment atoms, and make ports from the selection. The displayed fragment definition holds the RDKit-validated mapped structure, drawn reference geometry, and the port directions, orders, and caps. Use **Fragment library** to test or edit definitions and exchange JSON. A custom palette controls which fragments and chemical properties the generator may use. Built-in definitions are read-only.

## Local access and limits

The application requires its per-launch session credential and an exact loopback Host. Changes also require the matching Origin. It uses bundled JavaScript, editor resources, and Indigo WASM. The content policy permits local WASM and inline CSS for the editor and viewer. Browser file pickers and downloads supply file access. Source SVG is preflighted, and visual previews use generated raster or SVG content.

Source uploads are limited to 25 MiB, local project uploads to 160 MiB on the wire, and small JSON definitions to 128 KiB. One generation job runs at a time. The server limits jobs to 100 candidates, 1,000 heavy atoms, 5,000 discrete trials, 1,000 coordinate trials, and 300 seconds of search. Limits cover the GUI even when overriding settings through JSON. The server can forcibly stop an unresponsive worker. Large runs and batch print canvases can require substantial desktop memory.
