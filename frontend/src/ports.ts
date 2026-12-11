import { SupportedFormat, type Ketcher } from "ketcher-core";

export interface PortSnapshot {
  atomMap: number;
  direction: [number, number];
  bondOrders: [1];
  required: false;
  cap: "implicit-hydrogen";
}

export function attachmentMap(current: number, existing: number[]): number {
  if (current > 0) {
    if (existing.filter((map) => map === current).length !== 1) {
      throw new Error("The selected atom map must be unique.");
    }
    return current;
  }
  const used = new Set(existing);
  let available = 1;
  while (used.has(available)) available++;
  return available;
}

export async function snapshotPort(ketcher: Ketcher) {
  const selected = ketcher.editor.selection()?.atoms;
  const id = selected?.[0];
  if (selected?.length !== 1 || id === undefined) {
    throw new Error("Select one atom to define a port.");
  }
  const atomIds = new Map<number, number>();
  const snapshot = ketcher.editor.struct().clone(null, null, false, atomIds);
  const snapshotId = atomIds.get(id);
  const atom =
    snapshotId === undefined ? undefined : snapshot.atoms.get(snapshotId);
  if (!atom) throw new Error("The selected atom is no longer available.");
  const maps = Array.from(
    snapshot.atoms.values(),
    (candidate) => candidate.aam,
  );
  const atomMap = attachmentMap(atom.aam, maps);
  atom.aam = atomMap;
  const formatter = ketcher.formatterFactory.create(
    SupportedFormat.molV3000,
    {},
    false,
    snapshot,
  );
  const molfile = await formatter.getStringFromStructureAsync(snapshot);
  const port: PortSnapshot = {
    atomMap,
    direction: [1, 0],
    bondOrders: [1],
    required: false,
    cap: "implicit-hydrogen",
  };
  return { molfile, port };
}
