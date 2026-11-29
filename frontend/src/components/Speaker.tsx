import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

type Voice = {
  language: VoiceLanguage;
  setLanguage: (value: VoiceLanguage) => void;
  muted: boolean;
  speaking: boolean;
  error: string;
  localOnly: boolean;
  setLocalOnly: (value: boolean) => void;
  toggle: () => void;
  say: (text: string) => void;
  stop: () => void;
  enableAudio: () => void;
};
type VoiceLanguage = "auto" | "hi-IN" | "en-IN";
export function VoiceSettings() {
  const voice = useSpeaker();
  return (
    <div className="voice-settings">
      <label>
        Spoken language
        <select
          value={voice.language}
          onChange={(e) => voice.setLanguage(e.target.value as VoiceLanguage)}
        >
          <option value="hi-IN">हिन्दी · Hindi</option>
          <option value="en-IN">Indian English</option>
          <option value="auto">Match the reply</option>
        </select>
      </label>
      <button
        type="button"
        className="button"
        disabled={voice.muted}
        onClick={() =>
          voice.speaking
            ? voice.stop()
            : voice.say(
                voice.language === "en-IN"
                  ? "Wow, look at that! Yeah, we can explore it together."
                  : "वाह, ये देखिए! हाँ… चलिए, इसे साथ में देखते हैं।",
              )
        }
      >
        {voice.speaking ? "Stop" : "Preview voice"}
      </button>
    </div>
  );
}
const Context = createContext<Voice | null>(null);
export function useSpeaker() {
  const value = useContext(Context);
  if (!value) throw new Error("Missing workspace voice");
  return value;
}

export function SpeakerProvider({ children }: { children: ReactNode }) {
  const [muted, setMuted] = useState(
    () => localStorage.getItem("geosearch-muted") === "yes",
  );
  const muteRef = useRef(muted);
  const [language, chooseLanguage] = useState<VoiceLanguage>(() => {
    const saved = localStorage.getItem("geosearch-voice-language");
    return saved === "en-IN" || saved === "auto" ? saved : "hi-IN";
  });
  const [localOnly, setDeviceMode] = useState(
    () => localStorage.getItem("geosearch-local-speech") === "yes",
  );
  const localRef = useRef(localOnly);
  const [speaking, setSpeaking] = useState(false),
    [error, setError] = useState("");
  const active = useRef(0),
    audio = useRef<HTMLAudioElement | null>(null);
  const resource = useRef(""),
    request = useRef<AbortController | null>(null);
  const utterance = useRef<SpeechSynthesisUtterance | null>(null);
  const context = useRef<AudioContext | null>(null);
  const source = useRef<AudioBufferSourceNode | null>(null);
  const enableAudio = useCallback(() => {
    if (!window.AudioContext || !navigator.userActivation?.isActive) return;
    try {
      context.current ??= new AudioContext();
      if (context.current.state === "suspended")
        void context.current.resume().catch(() => {});
    } catch {
      /* HTML audio is available on browsers without Web Audio. */
    }
  }, []);
  const stop = useCallback(() => {
    active.current++;
    request.current?.abort();
    if (source.current) {
      source.current.onended = null;
      source.current.stop();
      source.current.disconnect();
      source.current = null;
    }
    if (utterance.current) {
      window.speechSynthesis?.cancel();
      utterance.current = null;
    }
    if (audio.current) {
      audio.current.pause();
      audio.current = null;
    }
    if (resource.current) {
      URL.revokeObjectURL(resource.current);
      resource.current = "";
    }
    setSpeaking(false);
    setError("");
  }, []);
  useEffect(
    () => () => {
      stop();
      if (context.current) void context.current.close();
      context.current = null;
    },
    [stop],
  );
  const say = useCallback(
    (text: string) => {
      stop();
      if (muteRef.current || !text.trim()) return;
      enableAudio();
      const id = active.current;
      const preference = language;
      setSpeaking(true);
      const synth = window.speechSynthesis;
      function deviceVoice(language: string, exact = false) {
        const voices = synth?.getVoices().filter((v) => v.localService) || [];
        const normalize = (s: string) => s.toLowerCase().replace(/_/g, "-");
        const target = normalize(language);
        return (
          voices.find((v) => normalize(v.lang) === target) ||
          (!exact &&
            voices.find(
              (v) => normalize(v.lang).split("-")[0] === target.split("-")[0],
            ))
        );
      }
      function playDevice(voice: SpeechSynthesisVoice) {
        const u = new SpeechSynthesisUtterance(text);
        u.voice = voice;
        u.lang = voice.lang;
        utterance.current = u;
        u.onend = () => {
          if (active.current === id) stop();
        };
        u.onerror = () => {
          if (active.current !== id) return;
          stop();
          setError("Your device could not play this voice. Try Listen again.");
        };
        synth.speak(u);
      }
      async function playReply() {
        if (active.current !== id) return;
        const controller = new AbortController();
        request.current = controller;
        try {
          const r = await fetch("/api/assistant/speak", {
            method: "POST",
            signal: controller.signal,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              text: text.slice(0, 1600),
              local_only: localRef.current,
              language: preference,
            }),
          });
          if (!r.ok) throw new Error("Voice unavailable");
          if (active.current !== id) return;
          const language = r.headers.get("Content-Language") || "en-IN";
          const regionalVoice = deviceVoice(language, true);
          if (r.headers.get("X-Voice-Provider") === "device" && regionalVoice) {
            playDevice(regionalVoice);
            return;
          }
          const blob = await r.blob();
          if (active.current !== id) return;
          const ctx = context.current;
          if (ctx?.state === "running") {
            const buffer = await ctx.decodeAudioData(await blob.arrayBuffer());
            if (active.current !== id) return;
            const node = ctx.createBufferSource();
            node.buffer = buffer;
            node.connect(ctx.destination);
            source.current = node;
            node.onended = () => {
              node.disconnect();
              if (active.current === id) {
                source.current = null;
                stop();
              }
            };
            node.start();
            return;
          }
          resource.current = URL.createObjectURL(blob);
          const player = new Audio(resource.current);
          audio.current = player;
          player.onended = () => {
            if (active.current === id) stop();
          };
          player.onerror = () => {
            if (active.current === id) {
              stop();
              setError("Audio could not play. Try Listen again.");
            }
          };
          await player.play();
        } catch {
          if (active.current === id) {
            const language = /[\u0900-\u097f]/.test(text)
              ? "hi-IN"
              : /[\u0980-\u09ff]/.test(text)
                ? "bn-IN"
                : "en-IN";
            const fallback = deviceVoice(language);
            if (fallback && (preference === "auto" || preference === language))
              playDevice(fallback);
            else {
              stop();
              setError(
                "No voice could play this reply. You can still read it on screen.",
              );
            }
          }
        }
      }
      void playReply();
    },
    [stop, language, enableAudio],
  );
  const toggle = () => {
    stop();
    muteRef.current = !muteRef.current;
    setMuted(muteRef.current);
    localStorage.setItem("geosearch-muted", muteRef.current ? "yes" : "no");
  };
  const setLocalOnly = (value: boolean) => {
    stop();
    localRef.current = value;
    setDeviceMode(value);
    localStorage.setItem("geosearch-local-speech", value ? "yes" : "no");
  };
  return (
    <Context.Provider
      value={{
        enableAudio,
        language,
        setLanguage: (next) => {
          stop();
          chooseLanguage(next);
          localStorage.setItem("geosearch-voice-language", next);
        },
        muted,
        speaking,
        error,
        toggle,
        say,
        stop,
        localOnly,
        setLocalOnly,
      }}
    >
      {children}
    </Context.Provider>
  );
}
