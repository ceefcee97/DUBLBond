import { useEffect, useState } from "react";
import { image, type Point, type Preparation } from "./api";

export default function PreparationPreview({
  preparation,
  path,
}: {
  preparation: Preparation;
  path: string;
}) {
  const { graph, document } = preparation;
  const [view, setView] = useState("geometry");
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [details, setDetails] = useState(false);

  useEffect(() => {
    if (view === "geometry" || view === "paths") return;
    let active = true;
    let current = "";
    void image(path + "/previews/" + view)
      .then((url) => {
        current = url;
        if (active) setPreview(url);
        else URL.revokeObjectURL(url);
      })
      .catch((problem: Error) => {
        if (active) setError(problem.message);
      });
    return () => {
      active = false;
      if (current) URL.revokeObjectURL(current);
    };
  }, [path, view, preparation]);

  const points = graph.edges.flatMap((edge) => edge.points);
  const all: Point[] = points.length
    ? points
    : graph.nodes.map(({ point }) => point);
  const [x0, y0, x1, y1] = all.reduce<[number, number, number, number]>(
    ([minX, minY, maxX, maxY], [x, y]) => [
      Math.min(x, minX),
      Math.min(-y, minY),
      Math.max(x, maxX),
      Math.max(-y, maxY),
    ],
    [Infinity, Infinity, -Infinity, -Infinity],
  );
  const scale = Math.max(x1 - x0, y1 - y0, 1);
  const pad = scale * 0.06;
  const lines = view === "paths" ? document.paths : graph.edges;
  const polyline = (list: Point[]) =>
    list.map(([x, y]) => x + "," + -y).join(" ");
  const cycles = new Set(graph.cycle_basis.flat());

  return (
    <div>
      <p>
        {document.image.format.toUpperCase()} · {graph.nodes.length} junctions ·{" "}
        {graph.edges.length} paths
      </p>
      <div className="controls">
        <label>
          Preparation view
          <select
            aria-describedby="prepare-help-view"
            value={view}
            onChange={(e) => {
              setPreview("");
              setError("");
              setView(e.target.value);
            }}
          >
            <option value="geometry">Junctions and paths</option>
            <option value="paths">Traced paths</option>
            <option value="source">Source preview</option>
            <option value="mask">Foreground mask</option>
            <option value="skeleton">Raster skeleton</option>
          </select>
        </label>
        <label className="check">
          <input
            type="checkbox"
            aria-describedby="prepare-help-features"
            checked={details}
            onChange={(e) => setDetails(e.target.checked)}
          />{" "}
          Geometry features
        </label>
      </div>
      {view === "geometry" || view === "paths" ? (
        <svg
          className="preview geometry"
          role="img"
          aria-label="Prepared drawing"
          viewBox={[
            x0 - pad,
            y0 - pad,
            x1 - x0 + 2 * pad,
            y1 - y0 + 2 * pad,
          ].join(" ")}
        >
          {lines.map(({ id, points: line }) => (
            <polyline
              key={id}
              points={polyline(line)}
              fill="none"
              stroke={details && cycles.has(id) ? "#993c21" : "currentColor"}
              strokeWidth={scale * 0.004}
            >
              <title>{id}</title>
            </polyline>
          ))}
          {view === "geometry" &&
            graph.nodes.map(({ id, point: [x, y] }) => (
              <circle key={id} cx={x} cy={-y} r={scale * 0.008}>
                <title>{id}</title>
              </circle>
            ))}
          {details &&
            graph.edges.flatMap((edge) =>
              edge.landmarks.map((i) => {
                const point = edge.points[i];
                return (
                  point && (
                    <circle
                      key={edge.id + "-" + i}
                      fill="#993c21"
                      cx={point[0]}
                      cy={-point[1]}
                      r={scale * 0.006}
                    >
                      <title>
                        {edge.id} landmark {i}
                      </title>
                    </circle>
                  )
                );
              }),
            )}
          {details &&
            graph.bridge_candidates.map((bridge, i) => (
              <polyline
                key={i}
                points={polyline(bridge.points)}
                fill="none"
                stroke="#37358c"
                strokeWidth={scale * 0.005}
                strokeDasharray={scale * 0.012}
              >
                <title>{bridge.reason}</title>
              </polyline>
            ))}
          {details &&
            graph.symmetry.map(({ axis, position }, i) => (
              <line
                key={i}
                x1={axis === "vertical" ? position : x0}
                x2={axis === "vertical" ? position : x1}
                y1={axis === "horizontal" ? -position : y0}
                y2={axis === "horizontal" ? -position : y1}
                stroke="#81582c"
                strokeWidth={scale * 0.003}
                strokeDasharray={scale * 0.01}
              >
                <title>{axis} reflection</title>
              </line>
            ))}
        </svg>
      ) : (
        preview && (
          <img className="preview" alt={"Preparation " + view} src={preview} />
        )
      )}
      {details && (
        <p>
          {graph.components} connected components · {graph.cycle_rank}{" "}
          independent cycles · {graph.bridge_candidates.length} bridge proposals
          · {graph.symmetry.length} detected reflections
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {document.diagnostics.map(({ message }, i) => (
        <p key={i}>{message}</p>
      ))}
    </div>
  );
}
