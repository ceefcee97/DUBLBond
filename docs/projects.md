# Projects and local libraries

Save a run to a portable project while creating its default exports:

```sh
dublbond generate drawing.svg --effort quick --output results --project drawing.dublbond
dublbond render drawing.dublbond --output preview.png
dublbond export drawing.dublbond --output candidates --formats svg,mol,cxsmiles
dublbond rerank drawing.dublbond --config ranking.yaml --output reranked.dublbond
```

Reranking adds a run to the output project and keeps the prior run and favorites. A project retains the source, normalized paths, multigraph, candidate identities and ordered layout, molecule scores, render settings, and the palette and fragments used during its runs. Reopening verifies chemistry from ordered graph data.

Use `preprocess`, `graph`, and `validate` for stage-level checks. `batch` accepts a directory of drawings and reports outcomes per image. `doctor` reports local dependencies without reaching the network. The CLI uses exit code 0 for success, 1 for conversion failure, 2 for rejected generation options, 3 for partial results, and 130 for cooperative interruption.

`dublbond fragments` and `dublbond palettes` accept `list`, `validate`, `import`, `export`, and `delete`. Built-ins are read-only. To choose a custom fragment during generation, import its JSON first and pass its ID with `--fragment`. Custom palettes use their saved ID with `--palette`. The optional `--library` selects an explicit local library directory.

Reuse a named configuration with `dublbond generate drawing.svg --preset my-preset`. Use `dublbond presets` to import, inspect, export, or remove named presets. Preset JSON contains the preset's `id` and a `config` object. Explicit generation options override saved settings.
