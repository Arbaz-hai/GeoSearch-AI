import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost } from "../api/client";
type Job = {
  id: string;
  source: string;
  state: string;
  total: number;
  done: number;
  added: number;
  duplicates: number;
  failed: number;
  errors: string[];
};

export function ImportQueue() {
  const client = useQueryClient();
  const [mode, setMode] = useState("path"),
    [path, setPath] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const snapshot = useRef("");
  const jobs = useQuery({
    queryKey: ["imports"],
    queryFn: () => apiFetch<Job[]>("/api/imports"),
    refetchInterval: 1500,
  });
  useEffect(() => {
    const signature =
      jobs.data?.map((j) => j.id + j.done + j.state).join("|") || "";
    if (signature !== snapshot.current) {
      snapshot.current = signature;
      for (const key of ["catalog", "health", "clusters"])
        client.invalidateQueries({ queryKey: [key] });
    }
  }, [jobs.data, client]);
  const add = useMutation({
    mutationFn: async (retry: string | null) => {
      if (retry) return apiPost("/api/imports/" + retry + "/retry", {});
      if (mode === "path") return apiPost("/api/imports/path", { path });
      const form = new FormData();
      form.append("file", file!);
      return apiFetch("/api/imports/upload", { method: "POST", body: form });
    },
    onSuccess: () => {
      jobs.refetch();
    },
  });
  return (
    <>
      <p className="modal-intro">
        For a large collection, enter its folder or ZIP path on this computer.
        Indexing continues in the background after you close this dialog.
      </p>
      <div className="segmented">
        {["path", "file"].map((x) => (
          <button
            key={x}
            onClick={() => setMode(x)}
            className={mode === x ? "selected" : ""}
          >
            {x === "path" ? "Local path" : "Upload file"}
          </button>
        ))}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate(null);
        }}
      >
        {mode === "path" ? (
          <label className="field">
            File, ZIP or folder path
            <input
              value={path}
              onChange={(e) => setPath(e.target.value)}
              required
            />
          </label>
        ) : (
          <label className="field">
            Imagery or ZIP · up to 32 GiB
            <input
              type="file"
              accept=".jpg,.jpeg,.png,.webp,.tif,.tiff,.cog,.jp2,.zip"
              required
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
          </label>
        )}
        <button
          className="button primary"
          disabled={add.isPending || (mode === "path" ? !path.trim() : !file)}
        >
          {add.isPending ? "Submitting…" : "Queue import"}
        </button>
      </form>
      {(add.error || jobs.error) && (
        <p className="notice error" role="alert">
          {(add.error || jobs.error)?.message}
        </p>
      )}
      {!!jobs.data?.length && (
        <section className="import-jobs">
          <h3>Recent imports</h3>
          {jobs.data.map((j) => (
            <article key={j.id}>
              <strong>{j.source}</strong>
              <span>
                {j.state} · {j.done}/{j.total}
              </span>
              {j.total > 0 && <progress value={j.done} max={j.total} />}
              <small>
                {j.added} added · {j.duplicates} duplicates · {j.failed} failed
              </small>
              {j.errors.map((e, i) => (
                <small key={i}>{e}</small>
              ))}
              {["failed", "partial", "interrupted"].includes(j.state) && (
                <button
                  className="text-link"
                  disabled={add.isPending}
                  onClick={() => add.mutate(j.id)}
                >
                  Retry import
                </button>
              )}
            </article>
          ))}
        </section>
      )}
    </>
  );
}
