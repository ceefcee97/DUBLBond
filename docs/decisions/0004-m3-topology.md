# 0004. Raster pixel topology and reflected geometry

Date 2026-12-10

Keep the custom eight-neighbor skeleton walker as the runtime implementation. Suppress diagonal shortcuts where an axial path already connects the two pixels. Consolidate a junction cluster only when the contraction preserves its exits and the cluster is a tree or a solid two-by-two pixel square. The square can introduce a graph cycle without enclosing a background pixel. Preserve other cyclic junction clusters.

The first benchmark found a false one-cycle result for all four raster cross variants. It also found that the original tiny-point SVG drew a closed circle despite declaring an isolated point. The fixture now uses an actual zero-length stroke with a round cap. The independent topology counts were preserved.

The 50-design corpus produced four raster resolutions in PNG and JPEG. The topology report checks all 46 SVGs with known counts and the 72 preregistered 256 px and 512 px clean raster variants. The corrected adapter scored 46/46 SVGs and 72/72 clean rasters. Skan 0.13.1 scored 71/72 on the same input masks, recording an extra cycle for `zigzag-512.jpg`. Keep Skan as an optional developer comparison. The complete evidence is `benchmarks/artifacts/m3/topology.json`.

Use distance to the actual source line segments when evaluating reflections. Comparing to discrete samples alone missed symmetry in the square fixture because the sampling interval and reflection were out of phase. Conservative simplification verifies changes against neighboring strokes and rolls back a simplification that would introduce or remove an intersection.

Inline SVG styles are restricted to supported declarations. Local references are bounded, and font-dependent SVG text fails with instructions to convert the text to paths. Packaged font support belongs in the later rendering work.
