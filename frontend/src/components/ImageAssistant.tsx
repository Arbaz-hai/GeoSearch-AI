import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Image as ImageIcon,
  Mic,
  Square,
  X,
  MapPin,
  Volume2,
} from "lucide-react";
import {
  findPlaces,
  observationPlace,
  observePlace,
  type Place,
} from "../api/map";
import { useSpeaker, VoiceSettings } from "./Speaker";
import { apiFetch, apiPost } from "../api/client";
import { AuthorizedImage } from "./AuthorizedImage";
import type { Scene } from "../Workspace";

type Hit = Scene & { region?: string; box?: number[]; match_basis?: string };
type Turn = {
  question: string;
  answer: string;
  matches: Hit[];
  subject: string;
  places?: Place[];
  tile?: string;
};

export function ImageAssistant({
  initial,
  inspect,
  openMap,
  initialQuestion,
}: {
  initial: Scene | null;
  inspect: (s: Scene) => void;
  openMap: (place: Place) => void;
  initialQuestion?: { text: string; id: number } | null;
}) {
  const [selected, setSelected] = useState(initial);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [voice, setVoice] = useState("");
  const [recording, setRecording] = useState(false);
  const [world, setWorld] = useState(false);
  const [review, setReview] = useState(
    () => localStorage.getItem("geosearch-review-voice") === "yes",
  );
  const voiceDraft = useRef(false);
  const speaker = useSpeaker();
  const local = speaker.localOnly;
  const { stop } = speaker;
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<number>();
  const live = useRef(true);
  const sent = useRef<number>();
  const reply = useRef<HTMLDivElement>(null);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      clearTimeout(timer.current);
      stop();
      if (recorder.current?.state === "recording") recorder.current.stop();
      recorder.current?.stream.getTracks().forEach((t) => t.stop());
    };
  }, [stop]);
  useEffect(() => {
    if (turns.length) reply.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);
  async function send(question: string, spoken = false) {
    if (!question.trim() || !live.current) return;
    stop();
    setPending("Looking at the evidence…");
    setError("");
    let published = false;
    try {
      const previousPlace = turns[turns.length - 1]?.places?.[0];
      const imageLocation = !selected
        ? observationPlace(question, previousPlace)
        : undefined;
      const mapRequest =
        world ||
        imageLocation ||
        (!selected &&
          /\b(?:map of|where is|where's|on (?:the |a )?map|(?:satellite|street) (?:view|imagery|image|map) (?:of|over)|zoom to|fly to|take me to)\b/i.test(
            question,
          ));
      let data: Omit<Turn, "question">;
      if (mapRequest) {
        const places =
          previousPlace && imageLocation === previousPlace.name
            ? [previousPlace]
            : await findPlaces(imageLocation || question);
        data = {
          answer: places.length
            ? "I found " +
              places[0].name +
              ". Open the map to view its latest available imagery."
            : "I couldn’t locate that place. Try a town, landmark, or latitude and longitude.",
          places: /\b(street|roads?) (view|map)\b/i.test(question)
            ? places.map((p) => ({ ...p, preferredLayer: "street" }))
            : places,
          matches: [],
          subject: question.slice(0, 200),
        };
        if (imageLocation && places.length) {
          if (!live.current) return;
          const found = { ...data, question };
          setTurns((prev) => [...prev, found]);
          published = true;
          setPending("Inspecting the latest satellite image…");
          try {
            const view = await observePlace(places[0], question);
            data.answer =
              places[0].name +
              " · " +
              view.layer +
              " · " +
              view.time +
              ". " +
              view.answer;
            data.tile = view.tile_url;
          } catch (e) {
            data.answer =
              "I found " + places[0].name + ". " + (e as Error).message;
          }
        }
      } else
        data = await apiPost<Omit<Turn, "question">>("/api/assistant/chat", {
          question,
          scene_id: selected?.scene_id,
          coverage_view: selected?.coverage_view || "aerial",
          language: speaker.language,
          previous_subject: turns[turns.length - 1]?.subject || "",
          previous_matches:
            [...turns]
              .reverse()
              .find((t) => t.matches.length || t.places)
              ?.matches.slice(0, 5)
              .map((hit) => hit.scene_id) || [],
        });
      if (!live.current) return;
      setTurns((prev) => [
        ...(published ? prev.slice(0, -1) : prev),
        { ...data, question },
      ]);
      setDraft("");
      setVoice("");
      voiceDraft.current = false;
      if (spoken) speaker.say(data.answer);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending("");
    }
  }
  useEffect(() => {
    if (initialQuestion && sent.current !== initialQuestion.id) {
      sent.current = initialQuestion.id;
      void send(initialQuestion.text);
    }
  }, [initialQuestion]);
  async function record() {
    speaker.enableAudio();
    if (recording) {
      recorder.current?.stop();
      return;
    }
    let stream: MediaStream | undefined;
    try {
      stop();
      setError("");
      setPending("Opening microphone…");
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!live.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const mic = new MediaRecorder(stream);
      recorder.current = mic;
      const chunks: BlobPart[] = [];
      mic.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      mic.onstop = async () => {
        clearTimeout(timer.current);
        mic.stream.getTracks().forEach((t) => t.stop());
        if (!live.current) return;
        setRecording(false);
        setPending("Transcribing…");
        try {
          const form = new FormData();
          form.append(
            "file",
            new Blob(chunks, { type: mic.mimeType }),
            mic.mimeType.includes("mp4") ? "voice.mp4" : "voice.webm",
          );
          form.append("local_only", String(local));
          const result = await apiFetch<{ text: string; provider: string }>(
            "/api/assistant/transcribe",
            { method: "POST", body: form },
          );
          if (!live.current) return;
          voiceDraft.current = !!result.text;
          setDraft(result.text);
          if (result.text && !review) {
            await send(result.text, true);
            return;
          }
          setVoice(
            result.text
              ? "Transcribed by " +
                  result.provider +
                  " · Review before sending."
              : "No speech detected.",
          );
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setPending("");
        }
      };
      mic.start();
      setRecording(true);
      setPending("");
      timer.current = window.setTimeout(() => {
        if (mic.state === "recording") mic.stop();
      }, 29000);
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop());
      setPending("");
      setError("Microphone unavailable. You can type your question below.");
    }
  }
  return (
    <div className="research-tool">
      <div className="page-heading">
        <div>
          <h1>Image chat</h1>
          <p>
            Describe what you’re looking for, then ask about a matching image.
          </p>
        </div>
      </div>
      {!selected && (
        <div className="segmented chat-scope" aria-label="Question scope">
          <button
            className={!world ? "selected" : ""}
            aria-pressed={!world}
            disabled={!!pending || recording}
            onClick={() => setWorld(false)}
          >
            Image library
          </button>
          <button
            className={world ? "selected" : ""}
            aria-pressed={world}
            disabled={!!pending || recording}
            onClick={() => setWorld(true)}
          >
            World map
          </button>
        </div>
      )}
      {!turns.length && (
        <div className="prompt-examples">
          {(selected
            ? ["What can you see?", "What is the source label?"]
            : world
              ? ["Show me a map of Kolkata", "What is visible around Mumbai?"]
              : [
                  "Show me houses",
                  "Find a winding river",
                  "Look for industrial buildings",
                ]
          ).map((q) => (
            <button
              className="button"
              disabled={!!pending || recording}
              key={q}
              onClick={() => send(q)}
            >
              {q}
            </button>
          ))}
        </div>
      )}
      <div aria-live="polite">
        {turns.map((t, i) => (
          <article className="chat-turn" key={i}>
            <h3>{t.question}</h3>
            <p>{t.answer}</p>
            {t.tile && (
              <a
                className="text-link"
                href={t.tile}
                target="_blank"
                rel="noreferrer"
              >
                View source satellite tile
              </a>
            )}
            <button
              className="text-link"
              disabled={speaker.muted || recording}
              onClick={() => speaker.say(t.answer)}
            >
              <Volume2 size={15} />
              Listen to reply
            </button>
            {t.places?.map((p) => (
              <button
                className="map-hit button"
                key={p.lat + "," + p.lon + p.name}
                onClick={() => openMap(p)}
              >
                <MapPin size={15} />
                {p.name}
              </button>
            ))}
            <div className="match-strip">
              {t.matches.map((hit) => (
                <div className="match" key={hit.scene_id}>
                  <button
                    className="match-photo"
                    onClick={() => inspect(hit)}
                    aria-label={"Inspect " + hit.source_id}
                  >
                    {hit.preview_path && (
                      <AuthorizedImage src={hit.preview_path} alt={hit.source_id} />
                    )}
                    {hit.box && hit.region !== "whole image" && (
                      <span
                        style={{
                          left: hit.box[0] * 100 + "%",
                          top: hit.box[1] * 100 + "%",
                          width: (hit.box[2] - hit.box[0]) * 100 + "%",
                          height: (hit.box[3] - hit.box[1]) * 100 + "%",
                        }}
                      />
                    )}
                  </button>
                  <strong>{hit.source_id}</strong>
                  <small>
                    {[hit.match_basis, hit.category || hit.region]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                  <button
                    className="text-link"
                    disabled={!!pending}
                    onClick={() => setSelected(hit)}
                  >
                    Ask about image
                  </button>
                </div>
              ))}
            </div>
          </article>
        ))}
      </div>
      <div ref={reply} className="chat-compose panel">
        {selected && (
          <div className="selected-scene">
            <ImageIcon size={16} />
            {selected.source_id}
            <button
              className="icon-button"
              onClick={() => setSelected(null)}
              aria-label="Search whole library"
            >
              <X size={16} />
            </button>
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            send(draft, voiceDraft.current);
          }}
        >
          <label className="field">
            {selected
              ? "Ask about this image"
              : world
                ? "Ask about a place"
                : "Ask the library"}
            <textarea
              id="chat-question"
              placeholder={
                selected
                  ? "What details are visible?"
                  : world
                    ? "Show me a map of…"
                    : "Find an image of…"
              }
              value={draft}
              maxLength={1200}
              onChange={(e) => setDraft(e.target.value)}
              required
            />
          </label>
          <div className="tool-actions">
            <button
              type="button"
              className="button"
              disabled={!!pending}
              onClick={record}
            >
              {recording ? <Square size={16} /> : <Mic size={16} />}{" "}
              {recording ? "Stop recording" : "Record question"}
            </button>
            <button
              className="button primary"
              disabled={!!pending || recording || !draft.trim()}
            >
              <ArrowUp size={16} />
              Send
            </button>
          </div>
        </form>
        <VoiceSettings />
        <label className="local-voice">
          <input
            type="checkbox"
            checked={!speaker.muted}
            onChange={speaker.toggle}
          />
          Speak replies to voice questions
        </label>
        <label className="local-voice">
          <input
            type="checkbox"
            disabled={recording || !!pending}
            checked={review}
            onChange={(e) => {
              setReview(e.target.checked);
              localStorage.setItem(
                "geosearch-review-voice",
                e.target.checked ? "yes" : "no",
              );
            }}
          />
          Review transcript before sending
        </label>
        <label className="local-voice">
          <input
            type="checkbox"
            checked={local}
            disabled={recording || !!pending}
            onChange={(e) => speaker.setLocalOnly(e.target.checked)}
          />{" "}
          Keep speech on this device
        </label>
        <p className="helper">
          {local
            ? "Whisper transcribes on this device. Hindi replies use the offline Priyamvada voice."
            : "Sarvam handles recordings and reads replies with Priya. Hindi playback can also work offline."}
        </p>
        <p role="status">{pending || voice}</p>
        {error && (
          <p role="alert" className="notice error">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
