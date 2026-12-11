import { useEffect, useState } from "react";
import {
  api,
  download,
  exportedText,
  image,
  type Candidate,
  type Depiction,
  type Project,
  type Style,
} from "./api";

const formats = ["svg", "png", "mol", "sdf", "smiles", "cxsmiles", "json"];

export default function Viewer({
  path,
  candidate,
  comparisonPath,
  initialStyle,
  projectPath,
  onSaveStyle,
}: {
  path: string;
  candidate: Candidate;
  comparisonPath?: string;
  initialStyle?: Style;
  projectPath: string;
  onSaveStyle: (item: Project) => void;
}) {
  const [layout, setLayout] = useState(initialStyle?.layout ?? "artistic");
  const [atoms, setAtoms] = useState(initialStyle?.atom_display ?? "skeletal");
  const [aromatic, setAromatic] = useState(
    initialStyle?.aromatic_style ?? "kekule",
  );
  const [color, setColor] = useState(
    initialStyle?.color_scheme ?? "monochrome",
  );
  const [lineWidth, setLineWidth] = useState(initialStyle?.line_width ?? 2);
  const [formula, setFormula] = useState(
    initialStyle?.include_formula ?? false,
  );
  const [annotation, setAnnotation] = useState(
    initialStyle?.include_smiles ?? false,
  );
  const [zoom, setZoom] = useState(1);
  const [comparison, setComparison] = useState<Depiction>();
  const [width, setWidth] = useState("");
  const [height, setHeight] = useState("");
  const [mode, setMode] = useState("artwork");
  const [art, setArt] = useState<Depiction>();
  const [diagnostic, setDiagnostic] = useState("");
  const [selected, setSelected] = useState("");
  const [format, setFormat] = useState("svg");
  const [dpi, setDpi] = useState(300);
  const [transparent, setTransparent] = useState(
    initialStyle?.background === "transparent",
  );
  const [explicit, setExplicit] = useState(false);
  const [message, setMessage] = useState("");
  const rendering = JSON.stringify({
    ...initialStyle,
    line_width: lineWidth,
    include_formula: formula,
    include_smiles: annotation,
    layout,
    atom_display: atoms,
    aromatic_style: aromatic,
    color_scheme: color,
    background: transparent ? "transparent" : "white",
  });

  useEffect(() => {
    let active = true;
    let source = "";
    if (mode === "artwork") {
      void api<Depiction>(path + "/render", "POST", rendering)
        .then((result) => {
          if (active) setArt(result);
        })
        .catch((error: Error) => {
          if (active) setMessage(error.message);
        });
    } else {
      void image(path + "/diagnostic?kind=" + mode)
        .then((url) => {
          source = url;
          if (active) setDiagnostic(url);
          else URL.revokeObjectURL(url);
        })
        .catch((error: Error) => {
          if (active) setMessage(error.message);
        });
    }
    return () => {
      active = false;
      if (source) URL.revokeObjectURL(source);
    };
  }, [path, mode, rendering]);

  useEffect(() => {
    if (!comparisonPath || mode !== "artwork") return;
    let active = true;
    void api<Depiction>(comparisonPath + "/render", "POST", rendering)
      .then((result) => {
        if (active) setComparison(result);
      })
      .catch((error: Error) => {
        if (active) setMessage(error.message);
      });
    return () => {
      active = false;
    };
  }, [comparisonPath, mode, rendering]);

  const canonical = candidate.validation.canonical_smiles;
  const properties = art?.atom_properties.find((item) => item.id === selected);
  const source = [
    ...Object.entries(art?.source_nodes ?? {}).filter(([, ids]) =>
      ids.includes(selected),
    ),
    ...Object.entries(art?.source_edges ?? {}).filter(
      ([, trace]) =>
        trace.atom_ids.includes(selected) || trace.bond_ids.includes(selected),
    ),
  ].map(([id]) => id);
  const molecularConfig = JSON.stringify({
    rendering: JSON.parse(rendering),
    export: {
      dpi,
      explicit_hydrogens: explicit,
      width_pixels: width ? Number(width) : null,
      height_pixels: height ? Number(height) : null,
    },
  });
  async function copy(format: "smiles" | "cxsmiles") {
    try {
      const value = await exportedText(
        path + "/export?format=" + format,
        molecularConfig,
      );
      await navigator.clipboard.writeText(value.trim());
      setMessage(format.toUpperCase() + " copied.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    }
  }
  const atom = art?.graph.atoms.find((item) => item.id === selected);
  const bond = art?.graph.bonds.find((item) => item.id === selected);
  const viewBox = /viewBox="([^"]+)"/.exec(art?.svg ?? "")?.[1];
  const positions = new Map(art?.atoms);
  const displayWidth = "min(" + zoom * 100 + "%, " + zoom * 32 + "rem)";

  return (
    <section className="panel" aria-labelledby="viewer-heading">
      <h2 id="viewer-heading">Candidate details</h2>
      <dl className="facts">
        <div>
          <dt>Formula</dt>
          <dd>{candidate.validation.formula}</dd>
        </div>
        <div>
          <dt>Validation</dt>
          <dd>{candidate.validation.valid ? "RDKit validated" : "Invalid"}</dd>
        </div>
        <div>
          <dt>SMILES</dt>
          <dd>
            <code data-testid="candidate-smiles">{canonical}</code>
          </dd>
        </div>
      </dl>
      {candidate.score && (
        <p>
          Overall {candidate.score.total.toFixed(1)} · visual match{" "}
          {candidate.score.visual_similarity.toFixed(1)} · drawing quality{" "}
          {candidate.score.depiction_quality.toFixed(1)}
        </p>
      )}
      {candidate.fragment_ids.length > 0 && (
        <p>Fragments used {candidate.fragment_ids.join(", ")}</p>
      )}
      <div className="controls">
        <button onClick={() => void copy("smiles")}>Copy SMILES</button>
        <button onClick={() => void copy("cxsmiles")}>Copy CXSMILES</button>
        <button
          onClick={() => {
            void api<Project>(projectPath + "/rendering", "PATCH", rendering)
              .then((item) => {
                onSaveStyle(item);
                setMessage("View settings saved to the project.");
              })
              .catch((error: Error) => setMessage(error.message));
          }}
        >
          Save view settings
        </button>
        <label>
          Zoom
          <input
            type="range"
            min={1}
            max={4}
            step={0.25}
            value={zoom}
            onChange={(e) => setZoom(e.target.valueAsNumber)}
          />
        </label>
        <button onClick={() => setZoom(1)}>Fit</button>
        <label>
          View
          <select
            value={mode}
            onChange={(e) => {
              setDiagnostic("");
              setMode(e.target.value);
            }}
          >
            <option value="artwork">Molecule</option>
            <option value="overlay">Source overlay</option>
            <option value="error-map">Error map</option>
          </select>
        </label>
        <label>
          Layout
          <select value={layout} onChange={(e) => setLayout(e.target.value)}>
            <option value="artistic">Artistic</option>
            <option value="conventional">Conventional</option>
          </select>
        </label>
        <label>
          Hydrogens
          <select value={atoms} onChange={(e) => setAtoms(e.target.value)}>
            <option value="skeletal">Skeletal</option>
            <option value="condensed">Condensed</option>
            <option value="expanded">Expanded</option>
          </select>
        </label>
        <label>
          Aromatic bonds
          <select
            value={aromatic}
            onChange={(e) => setAromatic(e.target.value)}
          >
            <option value="kekule">Kekulé</option>
            <option value="circle">Circle</option>
          </select>
        </label>
        <label>
          Color
          <select value={color} onChange={(e) => setColor(e.target.value)}>
            <option value="monochrome">Monochrome</option>
            <option value="element">Element colors</option>
          </select>
        </label>
      </div>
      {mode === "artwork" && art && (
        <>
          <div className="comparison">
            <div
              className="viewport"
              tabIndex={0}
              aria-label="Scrollable molecule artwork"
            >
              <div className="artwork" style={{ width: displayWidth }}>
                <img
                  alt="Molecular artwork"
                  src={"data:image/svg+xml," + encodeURIComponent(art.svg)}
                />
                {viewBox && (
                  <svg viewBox={viewBox} aria-label="Molecule atoms and bonds">
                    {art.bonds.map(([id, a, b]) => {
                      const start = positions.get(a);
                      const end = positions.get(b);
                      return (
                        start &&
                        end && (
                          <line
                            key={id}
                            className={selected === id ? "selected" : ""}
                            x1={start[0]}
                            y1={start[1]}
                            x2={end[0]}
                            y2={end[1]}
                            onClick={() => setSelected(id)}
                          />
                        )
                      );
                    })}
                    {art.atoms.map(([id, [x, y]]) => (
                      <circle
                        key={id}
                        className={selected === id ? "selected" : ""}
                        cx={x}
                        cy={y}
                        r={5}
                        onClick={() => setSelected(id)}
                      />
                    ))}
                  </svg>
                )}
              </div>
            </div>
            {comparisonPath && comparison && (
              <div
                className="viewport"
                tabIndex={0}
                aria-label="Scrollable comparison artwork"
              >
                <img
                  alt="Comparison molecule"
                  style={{ width: displayWidth }}
                  src={
                    "data:image/svg+xml," + encodeURIComponent(comparison.svg)
                  }
                />
              </div>
            )}
          </div>
          <label>
            Inspect atom or bond
            <select
              value={selected}
              onChange={(e) => setSelected(e.target.value)}
            >
              <option value="">Choose atom or bond</option>
              {art.atoms.map(([id]) => (
                <option key={id} value={id}>
                  Atom {id}
                </option>
              ))}
              {art.bonds.map(([id]) => (
                <option key={id} value={id}>
                  Bond {id}
                </option>
              ))}
            </select>
          </label>
          {(atom || bond || selected) && (
            <p role="status">
              {atom
                ? atom.element
                : bond
                  ? bond.order + " bond"
                  : "Depicted hydrogen"}{" "}
              {selected}
              {atom && properties && (
                <>
                  {" "}
                  · index {properties.index} · charge {atom.formal_charge} ·{" "}
                  {properties.hydrogens} H · valence {properties.valence} ·{" "}
                  {properties.hybridization}
                </>
              )}
              {source.length > 0 && <> · source {source.join(", ")}</>}
            </p>
          )}
          {art.diagnostics.map(({ message }, i) => (
            <p key={i}>{message}</p>
          ))}
        </>
      )}
      {mode !== "artwork" && diagnostic && (
        <img
          className="preview"
          alt={mode === "overlay" ? "Source overlay" : "Error map"}
          src={diagnostic}
        />
      )}
      <details>
        <summary>Artwork and print settings</summary>
        <div className="controls">
          <label>
            Line width
            <input
              type="number"
              min={0.1}
              max={20}
              step={0.1}
              value={lineWidth}
              onChange={(e) => setLineWidth(e.target.valueAsNumber)}
            />
          </label>
          <label>
            Width in pixels
            <input
              type="number"
              min={1}
              value={width}
              onChange={(e) => setWidth(e.target.value)}
            />
          </label>
          <label>
            Height in pixels
            <input
              type="number"
              min={1}
              value={height}
              onChange={(e) => setHeight(e.target.value)}
            />
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={formula}
              onChange={(e) => setFormula(e.target.checked)}
            />{" "}
            Formula annotation
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={annotation}
              onChange={(e) => setAnnotation(e.target.checked)}
            />{" "}
            SMILES annotation
          </label>
        </div>
      </details>
      <div className="controls export">
        <label>
          Format
          <select value={format} onChange={(e) => setFormat(e.target.value)}>
            {formats.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          PNG DPI
          <input
            type="number"
            min={1}
            value={dpi}
            onChange={(e) => setDpi(e.target.valueAsNumber)}
          />
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={transparent}
            onChange={(e) => setTransparent(e.target.checked)}
          />{" "}
          Transparent background
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={explicit}
            onChange={(e) => setExplicit(e.target.checked)}
          />{" "}
          Export explicit hydrogens
        </label>
        <button
          onClick={() => {
            setMessage("");
            void download(
              path + "/export?format=" + format,
              molecularConfig,
            ).catch((error: Error) => setMessage(error.message));
          }}
        >
          Download candidate
        </button>
      </div>
      {message && <p role="alert">{message}</p>}
    </section>
  );
}
