const token =
  document.querySelector<HTMLMetaElement>('meta[name="dublbond-session"]')
    ?.content ?? "";

export type Point = [number, number];

export interface Style {
  layout?: string;
  atom_display?: string;
  aromatic_style?: string;
  color_scheme?: string;
  background?: string;
  line_width?: number;
  include_formula?: boolean;
  include_smiles?: boolean;
}

export interface Project {
  id: string;
  title: string;
  runs: { id: string; count: number; seed: string }[];
  favorites: [string, string][];
  rendering: Style | null;
  config_json: string | null;
}

export interface Preparation {
  document: {
    image: { format: string };
    diagnostics: { message: string }[];
    paths: { id: string; points: Point[] }[];
  };
  graph: {
    nodes: { id: string; point: Point }[];
    edges: { id: string; points: Point[]; landmarks: number[] }[];
    cycle_basis: string[][];
    bridge_candidates: { points: [Point, Point]; reason: string }[];
    symmetry: { axis: string; position: number }[];
    components: number;
    cycle_rank: number;
  };
}

export interface Candidate {
  id: string;
  mode: string;
  fragment_ids: string[];
  validation: {
    canonical_smiles: string;
    formula: string;
    valid: boolean;
    heavy_atoms: number;
    components: number;
  };
  score: {
    total: number;
    visual_similarity: number;
    depiction_quality: number;
    chemical_plausibility: number | null;
  } | null;
}

export interface CandidateList {
  run: string | null;
  candidates: Candidate[];
}

export interface Job {
  id: string;
  status: string;
  progress: { stage?: string; evaluations?: number; limit?: number };
  diagnostics: { message: string }[];
  valid_candidates: number;
}

export interface Depiction {
  svg: string;
  atoms: [string, Point][];
  bonds: [string, string, string][];
  diagnostics: { message: string }[];
  atom_properties: {
    id: string;
    index: number;
    hydrogens: number;
    valence: number;
    hybridization: string;
  }[];
  source_nodes: Record<string, string[]>;
  source_edges: Record<string, { bond_ids: string[]; atom_ids: string[] }>;
  graph: {
    atoms: { id: string; element: string; formal_charge: number }[];
    bonds: { id: string; order: string }[];
  };
}

export interface LibraryItem {
  id: string;
  name: string;
}

async function send(path: string, method = "GET", body?: BodyInit) {
  const response = await fetch("/api/v1" + path, {
    method,
    headers: { "X-Dublbond-Session": token },
    body,
  });
  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as {
      message?: string;
    } | null;
    throw new Error(
      error?.message ?? "Local request failed (" + response.status + ").",
    );
  }
  return response;
}

export async function api<T>(
  path: string,
  method = "GET",
  body?: BodyInit,
): Promise<T> {
  return (await (await send(path, method, body)).json()) as T;
}

export async function image(path: string) {
  return URL.createObjectURL(await (await send(path)).blob());
}

export function saveConfig(serialized: string) {
  saveBlob(
    "dublbond.config.json",
    new Blob([serialized], { type: "application/json" }),
  );
}

export function saveJson(name: string, value: unknown) {
  saveBlob(
    name,
    new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
  );
}

export async function exportedText(path: string, body: string) {
  return (await send(path, "POST", body)).text();
}

export async function download(path: string, body?: string) {
  const response = await send(path, body === undefined ? "GET" : "POST", body);
  const name = /filename="([^"]+)"/.exec(
    response.headers.get("Content-Disposition") ?? "",
  )?.[1];
  saveBlob(name ?? "dublbond-output", await response.blob());
}

function saveBlob(name: string, blob: Blob) {
  const href = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = href;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(href), 1000);
}
