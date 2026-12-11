import { useMemo, useState } from "react";
import { SupportedFormat, type Ketcher } from "ketcher-core";
import { Editor } from "ketcher-react";
import { StandaloneStructServiceProvider } from "ketcher-standalone";
import "ketcher-react/dist/index.css";
import { api, type LibraryItem } from "./api";
import { attachmentMap } from "./ports";

async function mapSelected(editor: Ketcher) {
  const selected = editor.editor.selection()?.atoms ?? [];
  if (selected.length < 1 || selected.length > 6) {
    throw new Error("Select one to six atoms for attachment ports.");
  }
  const atomIds = new Map<number, number>();
  const structure = editor.editor.struct().clone(null, null, false, atomIds);
  const existing = Array.from(structure.atoms.values(), (atom) => atom.aam);
  const maps = selected.map((id) => {
    const pos = atomIds.get(id);
    const atom = pos === undefined ? undefined : structure.atoms.get(pos);
    if (!atom) throw new Error("An attachment atom is no longer available.");
    const map = attachmentMap(atom.aam, existing);
    if (atom.aam !== map) existing.push(map);
    atom.aam = map;
    return map;
  });
  const formatter = editor.formatterFactory.create(
    SupportedFormat.molV3000,
    {},
    false,
    structure,
  );
  return {
    maps,
    molfile: await formatter.getStringFromStructureAsync(structure),
  };
}

export default function FragmentEditor({
  onSave,
}: {
  onSave: () => Promise<void>;
}) {
  const provider = useMemo(() => new StandaloneStructServiceProvider(), []);
  const [editor, setEditor] = useState<Ketcher>();
  const [structure, setStructure] = useState("");
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const [template, setTemplate] = useState("");
  const [message, setMessage] = useState("");

  async function run(action: () => Promise<unknown>) {
    setMessage("");
    try {
      await action();
    } catch (error) {
      setMessage(String(error instanceof Error ? error.message : error));
    }
  }

  return (
    <section aria-labelledby="fragment-heading" className="panel">
      <h2 id="fragment-heading">Fragment editor</h2>
      <div className="editor">
        <Editor
          errorHandler={setMessage}
          staticResourcesUrl=""
          structServiceProvider={provider}
          onInit={setEditor}
        />
      </div>
      <div className="controls">
        <label>
          SMILES or Molfile
          <textarea
            value={structure}
            onChange={(e) => setStructure(e.target.value)}
          />
        </label>
        <button
          disabled={!editor || !structure.trim()}
          onClick={() =>
            void run(async () => {
              await editor?.setMolecule(structure);
              setTemplate("");
              setMessage(
                "Structure loaded. Select attachment atoms in the editor.",
              );
            })
          }
        >
          Load structure
        </button>
        <label>
          Fragment ID
          <input value={id} onChange={(e) => setId(e.target.value)} />
        </label>
        <label>
          Fragment name
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <button
          disabled={!editor || !id || !name}
          onClick={() =>
            void run(async () => {
              if (!editor) return;
              const mapped = await mapSelected(editor);
              const item = await api(
                "/editor/template",
                "POST",
                JSON.stringify({ ...mapped, id, name }),
              );
              setTemplate(JSON.stringify(item, null, 2));
              setMessage("Attachment ports validated.");
            })
          }
        >
          Make ports from selection
        </button>
      </div>
      {template && (
        <label>
          Fragment template JSON
          <textarea
            rows={8}
            value={template}
            onChange={(e) => setTemplate(e.target.value)}
          />
        </label>
      )}
      <button
        disabled={!template}
        onClick={() =>
          void run(async () => {
            const saved = await api<LibraryItem>(
              "/fragments",
              "POST",
              template,
            );
            await onSave();
            setMessage("Saved " + saved.name + ".");
          })
        }
      >
        Save fragment
      </button>
      <p role="status">{message}</p>
    </section>
  );
}
