import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch, apiPost } from "../api/client";

type Config = {
  google_client_id: string;
  picker_key: string;
  google_project_number: string;
  clip: boolean;
  sarvam: boolean;
  whisper: boolean;
  text_model: string | null;
  vision_model: string | null;
};
type Identity = { credential: string };
type Access = { access_token: string; error?: string };
type Pick = { action: string; docs?: { id: string }[] };
// Third-party scripts provide the GIS and Picker objects when a user connects.
declare global {
  interface Window {
    google: any;
    gapi: any;
  }
}
const scripts = new Map<string, Promise<void>>();
function script(url: string) {
  let pending = scripts.get(url);
  if (!pending) {
    pending = new Promise<void>((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = url;
      tag.async = true;
      tag.onload = () => resolve();
      tag.onerror = () => {
        scripts.delete(url);
        tag.remove();
        reject(new Error("Could not load Google services."));
      };
      document.head.appendChild(tag);
    });
    scripts.set(url, pending);
  }
  return pending;
}
function useConfig() {
  return useQuery({
    queryKey: ["integrations"],
    queryFn: () => apiFetch<Config>("/api/integrations"),
  });
}
function useAuthConfig() {
  return useQuery({
    queryKey: ["auth-config"],
    queryFn: () => apiFetch<{ google_client_id: string }>("/api/auth/config"),
  });
}
const gis = "https://accounts.google.com/gsi/client";

export function AssistantStatus() {
  const info = useConfig();
  if (!info.data)
    return (
      <p role="status">
        {info.isError
          ? "Assistant status unavailable."
          : "Reading assistant status…"}
      </p>
    );
  const d = info.data;
  return (
    <>
      <h2>Image chat &amp; voice</h2>
      <dl>
        <dt>Semantic index</dt>
        <dd>{d.clip ? "CLIP · Qdrant" : "Encoder unavailable"}</dd>
        <dt>Language model</dt>
        <dd>{d.text_model || "Ollama model unavailable"}</dd>
        <dt>Image answers</dt>
        <dd>{d.vision_model || "Vision model unavailable"}</dd>
        <dt>Voice input</dt>
        <dd>
          {[d.sarvam ? "Sarvam" : "", d.whisper ? "Local Whisper" : ""]
            .filter(Boolean)
            .join(" / ") || "Unavailable"}
        </dd>
      </dl>
    </>
  );
}

export function GoogleSignIn({ signedIn }: { signedIn: () => void }) {
  const { data } = useAuthConfig();
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const callback = useRef(signedIn);
  callback.current = signedIn;
  useEffect(() => {
    if (!data?.google_client_id) return;
    let active = true;
    script(gis)
      .then(() => {
        if (!active || !ref.current) return;
        window.google.accounts.id.initialize({
          client_id: data.google_client_id,
          callback: async ({ credential }: Identity) => {
            try {
              const result = await apiPost<{ token: string; username: string }>(
                "/api/auth/google",
                { credential },
              );
              localStorage.setItem("geosearch-token", result.token);
              localStorage.setItem("geosearch-user", result.username);
              callback.current();
            } catch (e) {
              setError((e as Error).message);
            }
          },
        });
        window.google.accounts.id.renderButton(ref.current, {
          type: "standard",
          theme: "outline",
          size: "large",
        });
      })
      .catch((e) => setError(e.message));
    return () => {
      active = false;
    };
  }, [data?.google_client_id]);
  return (
    <div className="google-login">
      <div ref={ref} />
      {!data?.google_client_id && (
        <p className="helper">
          Google sign-in needs a web OAuth client ID in workspace configuration.
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

async function token(config: Config): Promise<string> {
  await script(gis);
  return new Promise((resolve, reject) => {
    const client = window.google.accounts.oauth2.initTokenClient({
      client_id: config.google_client_id,
      scope: "openid email https://www.googleapis.com/auth/drive.file",
      callback: (r: Access) =>
        r.access_token
          ? resolve(r.access_token)
          : reject(new Error("Google authorization was declined.")),
      error_callback: () =>
        reject(new Error("Google authorization was closed.")),
    });
    client.requestAccessToken();
  });
}
async function pick(
  config: Config,
  access: string,
): Promise<string | undefined> {
  await script("https://apis.google.com/js/api.js");
  await new Promise<void>((resolve, reject) =>
    window.gapi.load("picker", {
      callback: resolve,
      onerror: () => reject(new Error("Picker unavailable.")),
    }),
  );
  const p = window.google.picker;
  return new Promise((resolve) =>
    new p.PickerBuilder()
      .addView(p.ViewId.DOCS)
      .setDeveloperKey(config.picker_key)
      .setAppId(config.google_project_number)
      .setOAuthToken(access)
      .setOrigin(window.location.origin)
      .setCallback((r: Pick) => {
        if (r.action === p.Action.PICKED) resolve(r.docs?.[0]?.id);
        else if (r.action === p.Action.CANCEL) resolve(undefined);
      })
      .build()
      .setVisible(true),
  );
}

export function DriveActions({ sceneId }: { sceneId?: string }) {
  const { data } = useConfig();
  const [busy, setBusy] = useState(false),
    [note, setNote] = useState(""),
    [link, setLink] = useState("");
  const [fileId, setFileId] = useState("");
  const signedIn = localStorage
    .getItem("geosearch-token")
    ?.startsWith("google-");
  async function run(op: "import" | "export") {
    if (!data) return;
    setBusy(true);
    setNote("");
    setLink("");
    try {
      const access = await token(data);
      const file =
        op === "import"
          ? data.picker_key
            ? await pick(data, access)
            : fileId.trim()
          : undefined;
      if (op === "import" && !file) return;
      const result = await apiPost<{ url?: string; id?: string }>(
        "/api/google/" + op,
        { access_token: access, file_id: file, scene_id: sceneId },
      );
      setLink(result.url || "");
      setNote(
        result.id
          ? "Import queued. Track it in Import imagery."
          : "Export saved.",
      );
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (sceneId && (!signedIn || !data?.google_client_id)) return null;
  return (
    <div className="drive-actions">
      {!sceneId && (
        <>
          <h2>Google Drive</h2>
          <p>
            Import images, Drawings, or a spreadsheet of Drive file IDs. Export
            the library catalog as a Google Sheet.
          </p>
        </>
      )}
      {!data?.google_client_id ? (
        <p className="helper">
          Set GOOGLE_CLIENT_ID, GOOGLE_PICKER_API_KEY and GOOGLE_PROJECT_NUMBER
          to connect.
        </p>
      ) : !signedIn ? (
        <p className="helper">Sign in with Google to connect your Drive.</p>
      ) : (
        <div className="tool-actions">
          {!sceneId && !data.picker_key && (
            <label className="field">
              Previously authorized Drive file ID
              <input
                value={fileId}
                onChange={(e) => setFileId(e.target.value)}
              />
              <small>
                Set GOOGLE_PICKER_API_KEY to browse and grant access to new
                files.
              </small>
            </label>
          )}
          {!sceneId && (
            <button
              className="button"
              disabled={busy || (!data.picker_key && !fileId.trim())}
              onClick={() => run("import")}
            >
              {data.picker_key ? "Choose from Drive" : "Import by file ID"}
            </button>
          )}
          <button
            className="button"
            disabled={busy}
            onClick={() => run("export")}
          >
            {sceneId ? "Save original to Drive" : "Export catalog to Sheets"}
          </button>
        </div>
      )}
      <span role="status">{busy ? "Connecting to Google…" : note}</span>{" "}
      {link && (
        <a className="text-link" href={link} target="_blank" rel="noreferrer">
          Open in Drive
        </a>
      )}
    </div>
  );
}
