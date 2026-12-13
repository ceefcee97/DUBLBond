const settings = [
  [
    "mode",
    "Mode",
    "Choose whether to trace the drawing with bonds, build it from reusable molecular fragments, or combine both approaches.",
  ],
  [
    "palette",
    "Palette",
    "Sets which atoms, bonds, and molecular fragments the generator can use.",
  ],
  [
    "effort",
    "Effort",
    "Sets how much searching and refinement to do, so higher settings can take longer.",
  ],
  [
    "seed",
    "Seed",
    "Using the same seed with the same drawing and settings repeats the same search choices.",
  ],
  [
    "candidates",
    "Candidates",
    "Sets how many different valid molecules the generator tries to return.",
  ],
  [
    "resolution",
    "Molecular resolution",
    "Controls how closely bonds are spaced along the drawing, with higher values generally using more atoms.",
  ],
  [
    "config",
    "Configuration overrides",
    "Lets you override settings with JSON, including options that do not appear in the form.",
  ],
  [
    "tracing",
    "Tracing",
    "Choose whether to trace the middle of each stroke or follow its edges.",
  ],
  [
    "trace-detail",
    "Trace detail",
    "Controls how much fine detail, such as small bends, the trace keeps.",
  ],
  [
    "heavy-atoms",
    "Maximum heavy atoms",
    "Limits how many atoms other than hydrogen each candidate can contain.",
  ],
  [
    "connectivity",
    "Connectivity",
    "Choose whether to require one connected molecule, prefer one, or keep separate parts of the drawing separate.",
  ],
  [
    "visual-weight",
    "Visual weight",
    "Controls how much resemblance to the drawing matters when ranking candidates.",
  ],
  [
    "view",
    "Preparation view",
    "Chooses what the preview shows, such as the original drawing or the paths traced from it.",
  ],
  [
    "features",
    "Geometry features",
    "Shows extra details in the preview, including important points, loops, possible connections, and symmetry.",
  ],
] as const;

export default function PrepareGuide() {
  return (
    <aside className="prepare-guide" aria-labelledby="prepare-guide-title">
      <h3 id="prepare-guide-title">What each setting does</h3>
      <dl>
        {settings.map(([id, name, description]) => (
          <div key={id}>
            <dt>{name}</dt>
            <dd id={"prepare-help-" + id}>{description}</dd>
          </div>
        ))}
      </dl>
    </aside>
  );
}
