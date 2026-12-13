import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  api,
  download,
  saveConfig,
  type CandidateList,
  type Job,
  type LibraryItem,
  type Preparation,
  type Project,
} from "./api";
import Viewer from "./viewer";
import PreparationPreview from "./preparation";
import PrepareGuide from "./prepare-guide";
import LibraryEditor from "./library";
import "./app.css";

const FragmentEditor = lazy(() => import("./fragment"));
const terminal = new Set(["completed", "partial", "failed", "cancelled"]);

function App() {
  const [project, setProject] = useState<Project>();
  const [prepared, setPrepared] = useState<Preparation>();
  const [job, setJob] = useState<Job>();
  const [results, setResults] = useState<CandidateList>({
    run: null,
    candidates: [],
  });
  const [selected, setSelected] = useState("");
  const [compare, setCompare] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("drawing");
  const [mode, setMode] = useState("hybrid");
  const [effort, setEffort] = useState("standard");
  const [palette, setPalette] = useState("mixed_organic");
  const [seed, setSeed] = useState("42");
  const [count, setCount] = useState(20);
  const [atomLimit, setAtomLimit] = useState(250);
  const [connectivity, setConnectivity] = useState("prefer_connected");
  const [resolution, setResolution] = useState(0.6);
  const [advanced, setAdvanced] = useState("{}");
  const [sort, setSort] = useState("total");
  const [filter, setFilter] = useState("all");
  const [detail, setDetail] = useState(0.8);
  const [trace, setTrace] = useState("centerline");
  const [favorites, setFavorites] = useState(false);
  const [exportSelection, setExportSelection] = useState<string[]>([]);
  const [score, setScore] = useState(0.7);
  const [palettes, setPalettes] = useState<LibraryItem[]>([]);
  const [fragments, setFragments] = useState<LibraryItem[]>([]);
  const [recoveries, setRecoveries] = useState<string[]>([]);
  const [recovery, setRecovery] = useState("");
  const [recent, setRecent] = useState<Project[]>([]);
  const [paletteId, setPaletteId] = useState("");
  const [paletteName, setPaletteName] = useState("");
  const [paletteElements, setPaletteElements] = useState("");
  const [paletteBonds, setPaletteBonds] = useState<string[]>([
    "single",
    "double",
    "triple",
    "aromatic",
  ]);
  const [paletteCharge, setPaletteCharge] = useState("0");
  const [paletteRadicals, setPaletteRadicals] = useState(false);
  const [paletteFragments, setPaletteFragments] = useState<string[]>([]);
  const [workingId, setWorkingId] = useState("");

  async function library() {
    const [loadedPalettes, loadedFragments] = await Promise.all([
      api<LibraryItem[]>("/palettes"),
      api<LibraryItem[]>("/fragments"),
    ]);
    setPalettes(loadedPalettes);
    setFragments(loadedFragments);
  }

  useEffect(() => {
    void library().catch((error: Error) => setMessage(error.message));
    void api<string[]>("/recovery")
      .then(setRecoveries)
      .catch((error: Error) => setMessage(error.message));
    const current = sessionStorage.getItem("dublbond-current-job");
    if (current) {
      const [projectId, jobId] = current.split("/");
      if (projectId && jobId) {
        void Promise.all([
          api<Project>("/projects/" + projectId),
          api<Job>("/jobs/" + jobId),
        ])
          .then(async ([state, resumed]) => {
            await showProject(state, false);
            setWorkingId(projectId);
            setJob(resumed);
          })
          .catch(() => sessionStorage.removeItem("dublbond-current-job"));
      }
    }
  }, []);

  async function task(action: () => Promise<unknown>) {
    setMessage("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  function configured() {
    const extra = JSON.parse(
      advanced,
      (key, value: unknown, context?: { source?: string }) => {
        if (key !== "random_seed" || typeof value !== "number") return value;
        if (context?.source) return context.source;
        if (!Number.isSafeInteger(value))
          throw new Error("Enter a large seed as decimal text.");
        return String(value);
      },
    ) as Record<string, Record<string, unknown>>;
    if (extra === null || typeof extra !== "object" || Array.isArray(extra)) {
      throw new Error("Advanced settings require a JSON object.");
    }
    const exactSeed = extra.generation?.random_seed ?? seed;
    if (
      typeof exactSeed !== "string" ||
      !/^\d{1,20}$/.test(exactSeed) ||
      BigInt(exactSeed) >= 18446744073709551616n
    ) {
      throw new Error("Enter a seed between 0 and 18446744073709551615.");
    }
    return JSON.stringify({
      ...extra,
      preprocessing: {
        tracing_mode: trace,
        detail_level: detail,
        ...extra.preprocessing,
      },
      generation: {
        mode,
        palette,
        num_candidates: count,
        max_heavy_atoms: atomLimit,
        connectivity,
        molecular_resolution: resolution,
        ...extra.generation,
        random_seed: exactSeed,
      },
      optimization: {
        effort,
        ...extra.optimization,
        weights: {
          visual_similarity: score,
          ...(extra.optimization?.weights as
            Record<string, number> | undefined),
        },
      },
    }).replace(
      /"random_seed":"\d+"/,
      '"random_seed":' + BigInt(exactSeed).toString(),
    );
  }

  async function showRun(id: string, run?: string) {
    const data = await api<CandidateList>(
      "/projects/" + id + "/candidates" + (run ? "?run=" + run : ""),
    );
    setResults(data);
    setCompare("");
    setExportSelection([]);
    setSelected(data.candidates[0]?.id ?? "");
  }

  async function showProject(item: Project, cleared = true) {
    setProject(item);
    setRecent(await api<Project[]>("/projects"));
    if (cleared) {
      sessionStorage.removeItem("dublbond-current-job");
      setPrepared(undefined);
      setJob(undefined);
      setTab("drawing");
    }
    await showRun(item.id);
  }

  async function useSource(title: string, source: Blob) {
    const item = await api<Project>(
      "/projects",
      "POST",
      JSON.stringify({ title }),
    );
    await api("/projects/" + item.id + "/source", "POST", source);
    await showProject(item);
    setPrepared(
      await api<Preparation>(
        "/projects/" + item.id + "/preprocess",
        "POST",
        configured(),
      ),
    );
  }

  const active = job !== undefined && !terminal.has(job.status);

  useEffect(() => {
    if (!active || !workingId || !job?.id) return;
    const id = job.id;
    const timer = window.setTimeout(() => {
      void api<Job>("/jobs/" + id)
        .then(async (updated) => {
          setJob(updated);
          if (terminal.has(updated.status)) {
            const data = await api<Project>("/projects/" + workingId);
            await showProject(data, false);
            setRecoveries(await api<string[]>("/recovery"));
          }
        })
        .catch((error: Error) => {
          setMessage(error.message);
          setJob(undefined);
        });
    }, 450);
    return () => window.clearTimeout(timer);
  }, [active, job, workingId]);

  const itemPath = project ? "/projects/" + project.id : "";
  const favorite = (id: string) =>
    project?.favorites.some(
      ([run, key]) => run === results.run && key === id,
    ) ?? false;
  const candidate = results.candidates.find((item) => item.id === selected);
  const ranked = results.candidates
    .filter(
      (item) =>
        (!favorites || favorite(item.id)) &&
        (filter === "all" ||
          (filter === "connected"
            ? item.validation.components === 1
            : item.mode === filter)),
    )
    .sort((a, b) => {
      if (sort === "heavy_atoms")
        return a.validation.heavy_atoms - b.validation.heavy_atoms;
      const metric = sort as
        | "total"
        | "visual_similarity"
        | "depiction_quality"
        | "chemical_plausibility";
      return (b.score?.[metric] ?? -1) - (a.score?.[metric] ?? -1);
    });

  return (
    <>
      <a href="#workspace" className="skip">
        Skip to workspace
      </a>
      <header>
        <h1>DUBLBond</h1>
        <nav aria-label="Workspaces">
          <button
            aria-pressed={tab === "drawing"}
            onClick={() => setTab("drawing")}
          >
            Drawing
          </button>
          <button
            aria-pressed={tab === "fragment"}
            onClick={() => setTab("fragment")}
          >
            Fragment editor
          </button>
          <button
            aria-pressed={tab === "palette"}
            onClick={() => setTab("palette")}
          >
            Palettes
          </button>
        </nav>
      </header>
      <main id="workspace">
        {message && (
          <p role="alert" className="notice">
            {message}
          </p>
        )}
        {tab === "fragment" && (
          <Suspense fallback={<p role="status">Loading offline editor…</p>}>
            <FragmentEditor onSave={library} />
            <section className="panel">
              <LibraryEditor
                kind="fragments"
                records={fragments}
                refresh={library}
              />
            </section>
          </Suspense>
        )}
        {tab === "palette" && (
          <section className="panel">
            <h2>Palettes</h2>
            <LibraryEditor
              kind="palettes"
              records={palettes}
              refresh={library}
            />
            <ul>
              {palettes.map(({ id, name }) => (
                <li key={id}>{name}</li>
              ))}
            </ul>
            <div className="controls">
              <label>
                Palette ID
                <input
                  value={paletteId}
                  onChange={(e) => setPaletteId(e.target.value)}
                />
              </label>
              <label>
                Palette name
                <input
                  value={paletteName}
                  onChange={(e) => setPaletteName(e.target.value)}
                />
              </label>
              <label>
                Allowed fragments
                <select
                  multiple
                  size={6}
                  value={paletteFragments}
                  onChange={(e) =>
                    setPaletteFragments(
                      Array.from(
                        e.target.selectedOptions,
                        (option) => option.value,
                      ),
                    )
                  }
                >
                  {fragments.map(({ id, name }) => (
                    <option value={id} key={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Allowed elements
                <input
                  placeholder="Default elements"
                  value={paletteElements}
                  onChange={(event) => setPaletteElements(event.target.value)}
                />
              </label>
              <label>
                Allowed bonds
                <select
                  multiple
                  value={paletteBonds}
                  onChange={(event) =>
                    setPaletteBonds(
                      Array.from(
                        event.target.selectedOptions,
                        (option) => option.value,
                      ),
                    )
                  }
                >
                  {["single", "double", "triple", "aromatic"].map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
              <label>
                Net charge
                <input
                  type="number"
                  value={paletteCharge}
                  onChange={(event) => setPaletteCharge(event.target.value)}
                />
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  checked={paletteRadicals}
                  onChange={(event) => setPaletteRadicals(event.target.checked)}
                />{" "}
                Allow radicals
              </label>
              <button
                disabled={
                  busy || !paletteId || !paletteName || !paletteFragments.length
                }
                onClick={() =>
                  void task(async () => {
                    await api(
                      "/palettes",
                      "POST",
                      JSON.stringify({
                        id: paletteId,
                        name: paletteName,
                        allowed_fragments: paletteFragments,
                        policy: {
                          allowed_elements: paletteElements.trim()
                            ? paletteElements.trim().split(/[,\s]+/)
                            : undefined,
                          allowed_bonds: paletteBonds,
                          net_charge:
                            paletteCharge === "" ? null : Number(paletteCharge),
                          allow_radicals: paletteRadicals,
                        },
                      }),
                    );
                    await library();
                    setPalette(paletteId);
                    setMessage("Saved palette " + paletteName + ".");
                  })
                }
              >
                Save palette
              </button>
            </div>
          </section>
        )}
        {tab === "drawing" && (
          <>
            <section className="panel" aria-labelledby="drawing-heading">
              <h2 id="drawing-heading">Source and project</h2>
              <div className="controls">
                <label>
                  Drawing file
                  <input
                    type="file"
                    accept=".svg,.png,.jpg,.jpeg"
                    disabled={active || busy}
                    onChange={(e) => {
                      const source = e.target.files?.[0];
                      e.target.value = "";
                      if (source)
                        void task(() => useSource(source.name, source));
                    }}
                  />
                </label>
                <label>
                  Project file
                  <input
                    type="file"
                    accept=".dublbond"
                    disabled={active || busy}
                    onChange={(e) => {
                      const source = e.target.files?.[0];
                      e.target.value = "";
                      if (source)
                        void task(async () =>
                          showProject(
                            await api<Project>(
                              "/projects/import",
                              "POST",
                              source,
                            ),
                          ),
                        );
                    }}
                  />
                </label>
                <button
                  disabled={active || busy}
                  onClick={() =>
                    void task(async () => {
                      const example = await fetch("./assets/butterfly.svg");
                      if (!example.ok)
                        throw new Error("The example is unavailable.");
                      await useSource("Butterfly", await example.blob());
                    })
                  }
                >
                  Open butterfly example
                </button>
                <button
                  disabled={active || busy}
                  onClick={() =>
                    void task(async () => {
                      const response = await fetch(
                        "./assets/butterfly.dublbond",
                      );
                      if (!response.ok)
                        throw new Error(
                          "The reference project is unavailable.",
                        );
                      await showProject(
                        await api<Project>(
                          "/projects/import",
                          "POST",
                          await response.blob(),
                        ),
                      );
                    })
                  }
                >
                  Open butterfly reference project
                </button>
                <button
                  disabled={busy || !project?.runs.length}
                  onClick={() =>
                    void task(() => download(itemPath + "/export"))
                  }
                >
                  Save project
                </button>
                {recent.length > 1 && (
                  <label>
                    Recent projects
                    <select
                      value={project?.id ?? ""}
                      disabled={active || busy}
                      onChange={(event) => {
                        const id = event.target.value;
                        if (id)
                          void task(async () =>
                            showProject(await api<Project>("/projects/" + id)),
                          );
                      }}
                    >
                      <option value="">Choose project</option>
                      {recent.map((entry) => (
                        <option key={entry.id} value={entry.id}>
                          {entry.title}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {recoveries.length > 0 && (
                  <>
                    <label>
                      Recovery snapshot
                      <select
                        value={recovery}
                        onChange={(e) => setRecovery(e.target.value)}
                      >
                        <option value="">Choose snapshot</option>
                        {recoveries.map((id) => (
                          <option key={id}>{id}</option>
                        ))}
                      </select>
                    </label>
                    <button
                      disabled={active || busy || !recovery}
                      onClick={() =>
                        void task(async () =>
                          showProject(
                            await api<Project>("/recovery/" + recovery, "POST"),
                          ),
                        )
                      }
                    >
                      Recover project
                    </button>
                  </>
                )}
              </div>
              {project && <p className="filename">{project.title}</p>}
            </section>
            {project && (
              <section className="panel" aria-labelledby="prepare-heading">
                <h2 id="prepare-heading">Prepare and generate</h2>
                <div className="prepare-layout">
                  <div className="prepare-settings">
                    <div className="controls">
                      <label>
                        Mode
                        <select
                          aria-describedby="prepare-help-mode"
                          value={mode}
                          onChange={(e) => setMode(e.target.value)}
                        >
                          <option value="hybrid">Hybrid</option>
                          <option value="outline">Outline</option>
                          <option value="scaffold">Scaffold</option>
                        </select>
                      </label>
                      <label>
                        Palette
                        <select
                          aria-describedby="prepare-help-palette"
                          value={palette}
                          onChange={(e) => setPalette(e.target.value)}
                        >
                          {palettes.map(({ id, name }) => (
                            <option value={id} key={id}>
                              {name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Effort
                        <select
                          aria-describedby="prepare-help-effort"
                          value={effort}
                          onChange={(e) => setEffort(e.target.value)}
                        >
                          <option value="quick">Quick</option>
                          <option value="standard">Standard</option>
                          <option value="thorough">Thorough</option>
                        </select>
                      </label>
                      <label>
                        Seed
                        <input
                          inputMode="numeric"
                          aria-describedby="prepare-help-seed"
                          value={seed}
                          onChange={(e) => setSeed(e.target.value)}
                        />
                      </label>
                      <label>
                        Candidates
                        <input
                          type="number"
                          min={1}
                          aria-describedby="prepare-help-candidates"
                          value={count}
                          onChange={(e) => setCount(e.target.valueAsNumber)}
                        />
                      </label>
                      <button
                        disabled={active || busy}
                        onClick={() =>
                          void task(async () =>
                            setPrepared(
                              await api<Preparation>(
                                itemPath + "/preprocess",
                                "POST",
                                configured(),
                              ),
                            ),
                          )
                        }
                      >
                        Preview preparation
                      </button>
                      <button
                        className="primary"
                        disabled={active || busy}
                        onClick={() =>
                          void task(async () => {
                            const started = await api<Job>(
                              itemPath + "/generate",
                              "POST",
                              configured(),
                            );
                            sessionStorage.setItem(
                              "dublbond-current-job",
                              project.id + "/" + started.id,
                            );
                            setWorkingId(project.id);
                            setJob(started);
                          })
                        }
                      >
                        Generate candidates
                      </button>
                    </div>
                    <details>
                      <summary>Advanced settings</summary>
                      <label>
                        Molecular resolution
                        <input
                          type="number"
                          min={0}
                          max={1}
                          step={0.05}
                          aria-describedby="prepare-help-resolution"
                          value={resolution}
                          onChange={(event) =>
                            setResolution(event.target.valueAsNumber)
                          }
                        />
                      </label>
                      <details>
                        <summary>Configuration JSON</summary>
                        <label>
                          Configuration overrides
                          <textarea
                            rows={6}
                            aria-describedby="prepare-help-config"
                            value={advanced}
                            onChange={(event) =>
                              setAdvanced(event.target.value)
                            }
                          />
                        </label>
                        <div className="controls">
                          <label>
                            Import configuration JSON
                            <input
                              type="file"
                              accept=".json"
                              onChange={(event) => {
                                const file = event.target.files?.[0];
                                if (file)
                                  void task(async () =>
                                    setAdvanced(await file.text()),
                                  );
                              }}
                            />
                          </label>
                          <button
                            onClick={() =>
                              void task(async () => saveConfig(configured()))
                            }
                          >
                            Save configuration
                          </button>
                          <button
                            disabled={!project.config_json}
                            onClick={() =>
                              setAdvanced(project.config_json ?? "{}")
                            }
                          >
                            Load last run configuration
                          </button>
                        </div>
                      </details>
                      <div className="controls">
                        <label>
                          Tracing
                          <select
                            aria-describedby="prepare-help-tracing"
                            value={trace}
                            onChange={(e) => setTrace(e.target.value)}
                          >
                            <option value="centerline">Centerline</option>
                            <option value="contour">Contour</option>
                          </select>
                        </label>
                        <label>
                          Trace detail
                          <input
                            type="number"
                            min={0}
                            max={1}
                            step={0.05}
                            aria-describedby="prepare-help-trace-detail"
                            value={detail}
                            onChange={(e) => setDetail(e.target.valueAsNumber)}
                          />
                        </label>
                        <label>
                          Maximum heavy atoms
                          <input
                            type="number"
                            min={1}
                            aria-describedby="prepare-help-heavy-atoms"
                            value={atomLimit}
                            onChange={(e) =>
                              setAtomLimit(e.target.valueAsNumber)
                            }
                          />
                        </label>
                        <label>
                          Connectivity
                          <select
                            aria-describedby="prepare-help-connectivity"
                            value={connectivity}
                            onChange={(e) => setConnectivity(e.target.value)}
                          >
                            <option value="prefer_connected">
                              Prefer connected
                            </option>
                            <option value="strict_connected">
                              Require connected
                            </option>
                            <option value="preserve_components">
                              Preserve components
                            </option>
                          </select>
                        </label>
                        <label>
                          Visual weight
                          <input
                            type="number"
                            min={0}
                            step={0.05}
                            aria-describedby="prepare-help-visual-weight"
                            value={score}
                            onChange={(e) => setScore(e.target.valueAsNumber)}
                          />
                        </label>
                      </div>
                    </details>
                  </div>
                  <PrepareGuide />
                  <div className="prepare-preview">
                    {job && (
                      <div className="job" aria-live="polite">
                        <p>
                          Generation {job.status}
                          {job.progress.stage ? " · " + job.progress.stage : ""}
                          {job.progress.evaluations != null
                            ? " · " + job.progress.evaluations + " evaluations"
                            : ""}
                        </p>
                        {active && (
                          <>
                            <progress
                              aria-label="Generation progress"
                              value={job.progress.evaluations}
                              max={job.progress.limit}
                            />
                            <button
                              disabled={busy || job.status === "cancelling"}
                              onClick={() =>
                                void task(async () =>
                                  setJob(
                                    await api<Job>(
                                      "/jobs/" + job.id + "/cancel",
                                      "POST",
                                    ),
                                  ),
                                )
                              }
                            >
                              Cancel generation
                            </button>
                          </>
                        )}
                        {job.diagnostics.map(({ message }, i) => (
                          <p key={i}>{message}</p>
                        ))}
                      </div>
                    )}
                    {prepared && (
                      <PreparationPreview
                        preparation={prepared}
                        path={itemPath}
                      />
                    )}
                  </div>
                </div>
              </section>
            )}
            {!!project?.runs.length && (
              <section className="panel" aria-labelledby="gallery-heading">
                <h2 id="gallery-heading">Candidate gallery</h2>
                <div className="controls">
                  <label>
                    Project history
                    <select
                      value={results.run ?? ""}
                      onChange={(e) =>
                        void task(() => showRun(project.id, e.target.value))
                      }
                    >
                      {project.runs.map((run, i) => (
                        <option key={run.id} value={run.id}>
                          Run {i + 1} · seed {run.seed} · {run.count} candidates
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={favorites}
                      onChange={(e) => setFavorites(e.target.checked)}
                    />{" "}
                    Favorites only
                  </label>
                  <label>
                    Sort candidates
                    <select
                      value={sort}
                      onChange={(event) => setSort(event.target.value)}
                    >
                      <option value="total">Overall</option>
                      <option value="visual_similarity">Visual match</option>
                      <option value="depiction_quality">Drawing quality</option>
                      <option value="chemical_plausibility">
                        Plausibility
                      </option>
                      <option value="heavy_atoms">Fewest heavy atoms</option>
                    </select>
                  </label>
                  <label>
                    Filter candidates
                    <select
                      value={filter}
                      onChange={(event) => setFilter(event.target.value)}
                    >
                      <option value="all">All candidates</option>
                      <option value="connected">Connected</option>
                      <option value="outline">Outline</option>
                      <option value="scaffold">Scaffold</option>
                      <option value="hybrid">Hybrid</option>
                    </select>
                  </label>
                  <button
                    disabled={busy || !results.run}
                    onClick={() =>
                      void task(async () => {
                        setProject(
                          await api<Project>(
                            itemPath + "/rerank?run=" + results.run,
                            "POST",
                            configured(),
                          ),
                        );
                        await showRun(project.id, results.run ?? undefined);
                      })
                    }
                  >
                    Rerank run
                  </button>
                </div>
                <div className="controls">
                  <button
                    disabled={busy || !exportSelection.length}
                    onClick={() =>
                      void task(() => {
                        const query = new URLSearchParams();
                        exportSelection.forEach((id) =>
                          query.append("cid", id),
                        );
                        return download(
                          itemPath +
                            "/runs/" +
                            results.run +
                            "/export?" +
                            query,
                          configured(),
                        );
                      })
                    }
                  >
                    Export selected candidates
                  </button>
                  <button
                    disabled={busy || !results.candidates.length}
                    onClick={() =>
                      void task(() =>
                        download(
                          itemPath + "/runs/" + results.run + "/export",
                          configured(),
                        ),
                      )
                    }
                  >
                    Export all candidates
                  </button>
                </div>
                <label>
                  Compare candidate
                  <select
                    value={compare}
                    onChange={(event) => setCompare(event.target.value)}
                  >
                    <option value="">Single candidate</option>
                    {ranked
                      .filter((item) => item.id !== selected)
                      .map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.validation.formula} · {item.id}
                        </option>
                      ))}
                  </select>
                </label>
                <ul className="candidate-list">
                  {ranked.map((item) => (
                    <li key={item.id}>
                      <input
                        type="checkbox"
                        aria-label={"Select " + item.id + " for export"}
                        checked={exportSelection.includes(item.id)}
                        onChange={(event) =>
                          setExportSelection(
                            event.target.checked
                              ? [...exportSelection, item.id]
                              : exportSelection.filter((id) => id !== item.id),
                          )
                        }
                      />
                      <button
                        aria-pressed={selected === item.id}
                        onClick={() => setSelected(item.id)}
                      >
                        {item.validation.formula} · {item.mode}
                        {item.score ? " · " + item.score.total.toFixed(1) : ""}
                      </button>
                      <button
                        aria-label={"Favorite " + item.id}
                        aria-pressed={favorite(item.id)}
                        onClick={() =>
                          void task(async () => {
                            setProject(
                              await api<Project>(
                                itemPath +
                                  "/favorite?" +
                                  new URLSearchParams({
                                    run: results.run ?? "",
                                    cid: item.id,
                                    enabled: String(!favorite(item.id)),
                                  }),
                                "POST",
                              ),
                            );
                          })
                        }
                      >
                        {favorite(item.id) ? "★" : "☆"}
                      </button>
                    </li>
                  ))}
                </ul>
                {!results.candidates.length && (
                  <p>No validated candidates in this run.</p>
                )}
              </section>
            )}
            {candidate && results.run && (
              <Viewer
                key={itemPath + "/" + results.run + "/" + candidate.id}
                candidate={candidate}
                initialStyle={project?.rendering ?? undefined}
                projectPath={itemPath}
                onSaveStyle={setProject}
                comparisonPath={
                  compare && compare !== candidate.id
                    ? itemPath +
                      "/runs/" +
                      results.run +
                      "/candidates/" +
                      compare
                    : undefined
                }
                path={
                  itemPath +
                  "/runs/" +
                  results.run +
                  "/candidates/" +
                  candidate.id
                }
              />
            )}
          </>
        )}
      </main>
    </>
  );
}

const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);
