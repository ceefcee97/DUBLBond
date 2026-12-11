import { useState } from "react";
import { createRoot } from "react-dom/client";
import type { Ketcher } from "ketcher-core";
import { Editor } from "ketcher-react";
import { StandaloneStructServiceProvider } from "ketcher-standalone";
import "ketcher-react/dist/index.css";
import { snapshotPort } from "./ports";
import "./study.css";

declare global {
  interface Window {
    dublbondEditor?: Ketcher;
  }
}

const provider = new StandaloneStructServiceProvider();

function App() {
  const [editor, setEditor] = useState<Ketcher>();
  const [input, setInput] = useState("CCO");
  const [molfile, setMolfile] = useState("");
  const [port, setPort] = useState("");
  const [smiles, setSmiles] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function perform(action: (ketcher: Ketcher) => Promise<void>) {
    if (!editor) return;
    setBusy(true);
    setError("");
    try {
      await action(editor);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <header>
        <h1>DUBLBond fragment editor study</h1>
        <p role="status">{editor ? "Editor ready" : "Starting local editor"}</p>
      </header>
      <div className="editor" data-testid="fragment-editor">
        <Editor
          staticResourcesUrl={import.meta.env.BASE_URL}
          structServiceProvider={provider}
          errorHandler={setError}
          onInit={(ketcher) => {
            window.dublbondEditor = ketcher;
            setEditor(ketcher);
          }}
        />
      </div>
      <section
        className="fragment-controls"
        aria-label="Fragment input and export"
      >
        <label>
          Molecule (SMILES or MOL)
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
          />
        </label>
        <div className="actions">
          <button
            disabled={!editor || busy || !input.trim()}
            onClick={() =>
              void perform(async (ketcher) => {
                await ketcher.setMolecule(input);
                setSmiles(await ketcher.getSmiles());
                setMolfile("");
                setPort("");
              })
            }
          >
            Load molecule
          </button>
          <button
            disabled={!editor || busy}
            onClick={() =>
              void perform(async (ketcher) => {
                setMolfile(await ketcher.getMolfile("v3000"));
                setSmiles(await ketcher.getSmiles());
                setPort("");
              })
            }
          >
            Export molecule
          </button>
          <button
            disabled={!editor || busy}
            onClick={() =>
              void perform(async (ketcher) => {
                const snapshot = await snapshotPort(ketcher);
                setMolfile(snapshot.molfile);
                setPort(JSON.stringify(snapshot.port, null, 2));
                setSmiles(await ketcher.getSmiles());
              })
            }
          >
            Export selected atom as port
          </button>
        </div>
        {!!error && <p role="alert">{error}</p>}
        <label>
          SMILES
          <input readOnly value={smiles} />
        </label>
        <div className="outputs">
          <label>
            V3000 MOL
            <textarea readOnly value={molfile} rows={8} />
          </label>
          <label>
            Port metadata
            <textarea readOnly value={port} rows={8} />
          </label>
        </div>
      </section>
    </main>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing editor root.");
createRoot(root).render(<App />);
