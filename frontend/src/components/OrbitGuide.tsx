import { useEffect, useState } from "react";
import { Volume2, VolumeX, Square, X, ChevronRight } from "lucide-react";
import { useSpeaker, VoiceSettings } from "./Speaker";

const guidance = {
  library:
    "Hi, I’m Pip. Pick a picture and we can look at it together. Have a place in mind? Let’s find it on the satellite map.",
  map: "Enter a city, landmark or coordinates. Choose a dated satellite layer or the street map. The crosshair marks the tile you can ask about.",
  chat: "What would you like to see? Tap Record question and ask me, the way you’d ask a friend. When you’re done, tap Stop recording and I’ll answer.",
  changes:
    "Try a library pair, or choose two images of the same place. Open Class masks to see what contributed to each area estimate.",
  collections:
    "These groups contain images with similar visual patterns. Select an image to inspect it.",
  search:
    "Type a landscape or choose an image to look for related scenes in your library.",
  system:
    "Here you can check model availability, connect Google Drive and manage your account.",
};
export type GuidePage = keyof typeof guidance;
const hindiGuidance: Record<GuidePage, string> = {
  library:
    "नमस्ते! मैं पिप हूँ। कौन सी तस्वीर देखें? कोई जगह मन में है, तो चलिए उसे नक्शे पर ढूँढते हैं।",
  map: "हाँ, इस नक्शे के बारे में भी पूछ सकते हैं। नक्शे को खिसकाइए, फिर बीच के निशान पर दिख रही जगह के बारे में पूछिए।",
  chat: "सवाल बोलने के लिए रिकॉर्ड दबाइए। बोलने के बाद स्टॉप दबाइए… फिर मैं जवाब दूँगी।",
  changes:
    "लाइब्रेरी से एक जोड़ी चुनिए, या एक ही जगह की दो तस्वीरें डालिए। फिर देखिए, पेड़ों और इमारतों का हिस्सा कितना बदला।",
  collections:
    "यहाँ मिलती-जुलती तस्वीरें एक साथ हैं। किसी तस्वीर को चुनकर उसके बारे में पूछिए।",
  search:
    "आप कैसी तस्वीर ढूँढ रहे हैं? कोई शब्द लिखिए, या मिलती-जुलती तस्वीरें खोजने के लिए अपनी तस्वीर चुनिए।",
  system: "यहाँ मॉडल की स्थिति देखिए और अपना गूगल खाता जोड़िए।",
};

function Pip({ talking }: { talking: boolean }) {
  return (
    <span aria-hidden className={"pip-pet " + (talking ? "pip-talking" : "")}>
      <i className="pip-cape" />
      <i className="pip-ear pip-left" />
      <i className="pip-ear pip-right" />
      <i className="pip-face">
        <i className="pip-mask" />
        <i className="pip-eye pip-left" />
        <i className="pip-eye pip-right" />
        <i className="pip-muzzle" />
        <i className="pip-nose" />
      </i>
    </span>
  );
}

export function OrbitGuide({
  page,
  go,
  ask,
}: {
  page: GuidePage;
  go: (p: GuidePage) => void;
  ask: (question: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const voice = useSpeaker();
  const guide =
    voice.language === "hi-IN" ? hindiGuidance[page] : guidance[page];
  const { stop } = voice;
  useEffect(() => {
    stop();
    setOpen(false);
  }, [page, stop]);
  useEffect(() => {
    if (!open) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        stop();
      }
    };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [open, stop]);
  function toggleGuide() {
    if (open) stop();
    else voice.say(guide);
    setOpen(!open);
  }
  return (
    <aside className="orbit-guide" aria-label="Pip workspace guide">
      {open && (
        <section className="guide-card" id="pip-help">
          <header>
            <strong>Pip · Field guide</strong>
            <button
              className="icon-button"
              aria-label="Close guide"
              onClick={toggleGuide}
            >
              <X size={16} />
            </button>
          </header>
          <p lang={voice.language === "hi-IN" ? "hi" : "en"}>{guide}</p>
          {page === "map" || page === "chat" ? (
            <button
              className="button primary"
              onClick={() => {
                toggleGuide();
                document
                  .getElementById(
                    page === "map" ? "map-question" : "chat-question",
                  )
                  ?.focus();
              }}
            >
              {page === "map" ? "Ask about this view" : "Write a question"}
            </button>
          ) : (
            <form
              className="pip-question"
              onSubmit={(e) => {
                e.preventDefault();
                if (question.trim()) {
                  toggleGuide();
                  ask(question.trim());
                  setQuestion("");
                }
              }}
            >
              <label className="field">
                Ask the image library
                <input
                  required
                  maxLength={1200}
                  placeholder="What are you looking for?"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                />
              </label>
              <button className="button primary" disabled={!question.trim()}>
                Ask
              </button>
            </form>
          )}
          <VoiceSettings />
          <div className="guide-shortcuts">
            {(
              [
                ["map", "Explore the map"],
                ["chat", "Ask by voice"],
                ["changes", "Compare two images"],
              ] as const
            )
              .filter(([p]) => p !== page)
              .map(([p, label]) => (
                <button className="text-link" key={p} onClick={() => go(p)}>
                  {label}
                  <ChevronRight size={14} />
                </button>
              ))}
          </div>
          <div className="guide-controls">
            <button className="text-link" onClick={voice.toggle}>
              {voice.muted ? <VolumeX size={16} /> : <Volume2 size={16} />}{" "}
              {voice.muted ? "Unmute" : "Mute"}
            </button>
            <button
              className="text-link"
              disabled={voice.muted}
              onClick={() => (voice.speaking ? stop() : voice.say(guide))}
            >
              {voice.speaking ? "Stop" : "Read guide"}
            </button>
          </div>
        </section>
      )}
      {voice.error && (
        <small role="status" className="guide-error">
          {voice.error}
        </small>
      )}
      <div className="guide-launch">
        {voice.speaking && !open && (
          <button
            aria-label="Stop speech"
            className="guide-stop"
            onClick={stop}
          >
            <Square size={13} />
          </button>
        )}
        <button
          className="pip-button"
          aria-label={open ? "Hide Pip guide" : "Meet Pip, your speaking guide"}
          aria-expanded={open}
          onClick={toggleGuide}
        >
          <Pip talking={voice.speaking} />
          <span>Ask Pip</span>
        </button>
      </div>
    </aside>
  );
}
