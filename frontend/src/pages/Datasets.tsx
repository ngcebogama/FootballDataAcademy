import { useCallback, useEffect, useState } from "react";
import { api, ApiError, getAccessToken } from "../api/client";
import type { DatasetOut, DatasetPreview } from "../api/types";

const API_BASE: string = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export default function Datasets() {
  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [selected, setSelected] = useState<DatasetOut | null>(null);
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const open = async (dataset: DatasetOut) => {
    setSelected(dataset);
    setBusyId(dataset.id);
    setError(null);
    try {
      setPreview(await api.get<DatasetPreview>(`/datasets/${dataset.id}/preview?limit=15`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not preview the dataset.");
    } finally {
      setBusyId(null);
    }
  };

  const load = useCallback(async () => {
    try {
      const list = await api.get<DatasetOut[]>("/datasets");
      setDatasets(list);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load datasets.");
    }
  }, []);

  const download = async (dataset: DatasetOut) => {
    const token = getAccessToken();
    const response = await fetch(`${API_BASE}/datasets/${dataset.id}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
    if (!response.ok) {
      setError("Download failed.");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = dataset.file_name;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <div className="section-head">
        <div>
          <h2>Football data playground</h2>
          <p>
            Plug-and-play dataset registry: upload CSV or JSON and it is profiled automatically. Use
            these datasets in the coding lab.
          </p>
        </div>
      </div>
      {error && <p className="error">{error}</p>}

      <div className="grid">
        {datasets.map((dataset) => (
          <div className="card" key={dataset.id}>
            <div className="module-top" style={{ display: "flex", justifyContent: "space-between" }}>
              <span className="week">{dataset.format.toUpperCase()}</span>
              <span className="badge">{dataset.row_count} rows</span>
            </div>
            <h3 style={{ margin: "7px 0" }}>{dataset.name}</h3>
            <p className="muted" style={{ fontSize: 12 }}>{dataset.description}</p>
            <p className="muted" style={{ fontSize: 11 }}>
              {dataset.file_name} · {dataset.column_count} columns · {(dataset.size_bytes / 1024).toFixed(1)} KB
            </p>
            <div className="actions" style={{ marginTop: 8 }}>
              <button className="btn" onClick={() => open(dataset)} disabled={busyId === dataset.id}>
                {busyId === dataset.id ? "Loading…" : "Preview"}
              </button>
              <button className="btn" onClick={() => download(dataset)}>
                Download
              </button>
            </div>
          </div>
        ))}
      </div>

      {selected && preview && (
        <div className="panel" style={{ marginTop: 18 }}>
          <div className="section-head" style={{ margin: 0 }}>
            <div>
              <h2 style={{ fontSize: 18 }}>{selected.name}</h2>
              <p>
                Showing {preview.rows.length} of {preview.total_rows} rows
              </p>
            </div>
          </div>
          <div style={{ overflowX: "auto", marginTop: 12 }}>
            <table>
              <thead>
                <tr>
                  {preview.columns.map((column) => (
                    <th key={column}>{column}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, index) => (
                  <tr key={index}>
                    {preview.columns.map((column) => (
                      <td key={column}>{String(row[column] ?? "")}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
