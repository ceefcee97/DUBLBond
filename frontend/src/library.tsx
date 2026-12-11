import { useState } from "react";
import { api, saveJson, type LibraryItem } from "./api";

export default function LibraryEditor({
  kind,
  records,
  refresh,
}: {
  kind: "fragments" | "palettes";
  records: LibraryItem[];
  refresh: () => Promise<void>;
}) {
  const [selected, setSelected] = useState("");
  const [definition, setDefinition] = useState("");
  const [message, setMessage] = useState("");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setMessage("");
    try {
      setMessage(await action());
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details>
      <summary>
        {kind === "fragments" ? "Fragment library" : "Palette definitions"}
      </summary>
      <div className="controls">
        <label>
          Search library
          <input value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <label>
          Library item
          <select
            value={selected}
            onChange={(e) => {
              const id = e.target.value;
              setSelected(id);
              const item = records.find((entry) => entry.id === id);
              setDefinition(item ? JSON.stringify(item, null, 2) : "");
            }}
          >
            <option value="">New definition</option>
            {records
              .filter((entry) =>
                (entry.name + " " + entry.id)
                  .toLowerCase()
                  .includes(query.toLowerCase()),
              )
              .map((entry) => (
                <option value={entry.id} key={entry.id}>
                  {entry.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Import library JSON
          <input
            type="file"
            accept=".json"
            onChange={(e) => {
              const input = e.target.files?.[0];
              const label = e.currentTarget;
              if (input)
                void run(async () => {
                  if (input.size > 128 * 1024)
                    throw new Error("The definition exceeds 128 KiB.");
                  setDefinition(await input.text());
                  setSelected("");
                  label.value = "";
                  return "Definition loaded.";
                });
            }}
          />
        </label>
        <button
          disabled={busy || !definition}
          onClick={() =>
            void run(async () => {
              const item = await api<LibraryItem>(
                "/" + kind + "/validate",
                "POST",
                definition,
              );
              return item.id + " validated.";
            })
          }
        >
          Validate definition
        </button>
        <button
          disabled={busy || !definition}
          onClick={() =>
            void run(async () => {
              const item = await api<LibraryItem>(
                "/" + kind,
                "POST",
                definition,
              );
              await refresh();
              setSelected(item.id);
              return "Saved " + item.name + ".";
            })
          }
        >
          Save as new item
        </button>
        <button
          disabled={busy || !selected || !definition}
          onClick={() =>
            void run(async () => {
              const current = JSON.parse(definition) as LibraryItem;
              if (current.id !== selected)
                throw new Error("Use Save as new item after changing the ID.");
              const item = await api<LibraryItem>(
                "/" + kind + "?overwrite=true",
                "POST",
                definition,
              );
              await refresh();
              return "Updated " + item.name + ".";
            })
          }
        >
          Update selected item
        </button>
        <button
          disabled={busy || !definition}
          onClick={() =>
            void run(async () => {
              const item = JSON.parse(definition) as LibraryItem;
              saveJson((item.id || "library-item") + ".json", item);
              return "Definition exported.";
            })
          }
        >
          Export JSON
        </button>
        <button
          disabled={busy || !selected}
          onClick={() => {
            if (window.confirm("Delete this custom library item?"))
              void run(async () => {
                await api(
                  "/" + kind + "/" + encodeURIComponent(selected),
                  "DELETE",
                );
                setSelected("");
                setDefinition("");
                await refresh();
                return "Library item deleted.";
              });
          }}
        >
          Delete selected item
        </button>
      </div>
      <label>
        Library definition
        <textarea
          rows={10}
          value={definition}
          onChange={(e) => setDefinition(e.target.value)}
        />
      </label>
      <p role="status">{message}</p>
    </details>
  );
}
