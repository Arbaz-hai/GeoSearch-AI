import { useEffect, useRef, useState } from "react";
import {
  CircleMarker,
  MapContainer,
  TileLayer,
  useMap,
  useMapEvents,
  ScaleControl,
} from "react-leaflet";
import { useQuery } from "@tanstack/react-query";
import { Crosshair, Search, Satellite, Volume2 } from "lucide-react";
import "leaflet/dist/leaflet.css";
import { apiPost, PUBLIC_DEMO } from "../api/client";
import {
  findPlaces,
  mapLayers,
  type Observation,
  type Place,
} from "../api/map";
import { useSpeaker } from "./Speaker";

export type { Place } from "../api/map";
type View = { lat: number; lon: number; zoom: number };
type Focus = { place: Place; zoom: number };
const STREET = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const osmCredit =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>';

function Camera({
  focus,
  maxZoom,
  report,
}: {
  focus: Focus | null;
  maxZoom: number;
  report: (v: View) => void;
}) {
  const map = useMap();
  useMapEvents({
    moveend: () => {
      const center = map.wrapLatLng(map.getCenter());
      report({ lat: center.lat, lon: center.lng, zoom: map.getZoom() });
    },
  });
  useEffect(() => {
    map.setMaxZoom(maxZoom);
  }, [map, maxZoom]);
  useEffect(() => {
    if (focus) {
      map.setView(
        [Math.max(-85, Math.min(85, focus.place.lat)), focus.place.lon],
        focus.zoom,
        { animate: false },
      );
    }
  }, [map, focus]);
  useEffect(() => {
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);
  return null;
}

export function SatelliteMap({ initial }: { initial: Place | null }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Place[]>([]);
  const [focus, setFocus] = useState<Focus | null>(
    initial
      ? { place: initial, zoom: initial.preferredLayer === "street" ? 14 : 8 }
      : null,
  );
  const [searching, setSearching] = useState(false),
    [searchNote, setSearchNote] = useState("");
  const [mode, setMode] = useState<string>(initial?.preferredLayer || "daily"),
    [day, setDay] = useState("");
  const [view, setView] = useState<View>({ lat: 20, lon: 10, zoom: 2 });
  const [question, setQuestion] = useState("");
  const [reading, setReading] = useState(false),
    [observation, setObservation] = useState<Observation | null>(null);
  const [readError, setReadError] = useState(""),
    [tileError, setTileError] = useState(false);
  const speech = useSpeaker();
  const catalog = useQuery({
    queryKey: ["satellite-layers"],
    queryFn: mapLayers,
    refetchInterval: 300000,
    retry: 1,
  });
  const layer = catalog.data?.layers.find((l) => l.key === mode);
  const stamp = mode === "daily" && day ? day : layer?.latest || "";
  const url = layer?.template.replace("{time}", stamp);
  const street = mode === "street";
  const place = focus?.place;
  const seq = useRef(0);
  useEffect(
    () => () => {
      seq.current++;
    },
    [],
  );
  useEffect(() => {
    setTileError(false);
  }, [url, mode]);
  useEffect(() => {
    seq.current++;
    setObservation(null);
    setReading(false);
    setReadError("");
  }, [view.lat, view.lon, view.zoom, url, mode]);
  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setSearchNote("");
    setResults([]);
    try {
      const found = await findPlaces(query);
      setResults(found);
      if (found.length) select(found[0]);
      else
        setSearchNote("No places found. Try a town, landmark, or coordinates.");
    } catch (e) {
      setSearchNote((e as Error).message);
    } finally {
      setSearching(false);
    }
  }
  function select(p: Place) {
    setFocus({
      place: p,
      zoom: street ? 13 : Math.min(layer?.max_zoom ?? 8, 8),
    });
  }
  async function inspect(prompt: string) {
    if ((!street && !layer) || !prompt.trim()) return;
    const request = ++seq.current;
    setReading(true);
    setReadError("");
    setObservation(null);
    try {
      const result = await apiPost<Observation>("/api/map/inspect", {
        ...view,
        lat: Math.max(-85, Math.min(85, view.lat)),
        layer: mode,
        time: stamp,
        question: prompt,
      });
      if (request === seq.current) setObservation(result);
    } catch (e) {
      if (request === seq.current) setReadError((e as Error).message);
    } finally {
      if (request === seq.current) setReading(false);
    }
  }
  return (
    <div className="orbit-workspace">
      <div className="page-heading">
        <div>
          <h1>Satellite map</h1>
          <p>
            {PUBLIC_DEMO
              ? "Search for a place and explore dated satellite and street map layers."
              : "Search a place, choose a map layer and ask about the area at the crosshair."}
          </p>
        </div>
      </div>
      <form className="orbit-search" onSubmit={search}>
        <Search size={19} />
        <input
          aria-label="Search the world map"
          maxLength={240}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Try “Show me a map of Kolkata” or coordinates"
        />
        <button
          className="button primary"
          disabled={searching || !query.trim()}
        >
          {searching ? "Searching…" : "Find place"}
        </button>
      </form>
      {searchNote && <p role="status">{searchNote}</p>}
      {results.length > 1 && (
        <div className="orbit-matches" aria-label="Matching places">
          {results.map((p, i) => (
            <button
              key={i}
              aria-pressed={place === p}
              onClick={() => select(p)}
            >
              {p.name}
            </button>
          ))}
        </div>
      )}
      <div className="map-tools">
        {!PUBLIC_DEMO && <button
          className="button map-ask-shortcut"
          onClick={() => document.getElementById("map-question")?.focus()}
        >
          Ask about this view ↓
        </button>}
        <label className="field">
          Map layer
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            {!catalog.data?.layers.length && (
              <option value="daily">Daily satellite</option>
            )}
            {catalog.data?.layers.map((l) => (
              <option value={l.key} key={l.key}>
                {l.name}
              </option>
            ))}
            <option value="street">Street map</option>
          </select>
        </label>
        {mode === "daily" && layer && (
          <label className="field">
            Observation date
            <input
              type="date"
              max={layer.latest.slice(0, 10)}
              min={layer.start}
              value={stamp}
              onChange={(e) => setDay(e.target.value)}
            />
          </label>
        )}
        {!street && (
          <button
            className="button"
            disabled={catalog.isFetching}
            onClick={() => {
              setDay("");
              catalog.refetch();
            }}
          >
            Latest observation
          </button>
        )}
      </div>
      <div className="orbit-map">
        <MapContainer
          center={[20, 10]}
          zoom={2}
          minZoom={2}
          maxZoom={19}
          scrollWheelZoom
          touchZoom
          worldCopyJump
          style={{ height: "100%", width: "100%" }}
        >
          <Camera focus={focus} maxZoom={street ? 19 : 12} report={setView} />
          {(street || url) && (
            <TileLayer
              key={street ? "street" : url}
              url={street ? STREET : url!}
              maxZoom={street ? 19 : 12}
              maxNativeZoom={street ? 19 : layer?.max_zoom}
              attribution={
                street
                  ? osmCredit
                  : 'Imagery: <a href="https://worldview.earthdata.nasa.gov/">NASA GIBS</a>'
              }
              eventHandlers={{ tileerror: () => setTileError(true) }}
            />
          )}
          {place && (
            <CircleMarker
              center={[place.lat, place.lon]}
              radius={7}
              pathOptions={{
                color: "#fff",
                weight: 3,
                fillColor: "#ef6652",
                fillOpacity: 1,
              }}
            />
          )}
          <ScaleControl imperial={false} />
        </MapContainer>
        <Crosshair className="map-crosshair" size={16} aria-hidden />
      </div>
      <div className="map-caption">
        <strong>{place ? "Pinned · " + place.name : "World view"}</strong>
        <span>
          {street
            ? "Street map"
            : stamp
              ? "Observation · " + stamp
              : "Looking up satellite observations…"}
        </span>
      </div>
      <small>
        Center · {view.lat.toFixed(3)}°, {view.lon.toFixed(3)}°{" "}
      </small>
      {street && (
        <small>
          <a
            target="_blank"
            rel="noreferrer"
            href={`https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${view.lat},${view.lon}`}
          >
            Open street-level imagery in Google Maps ↗
          </a>
        </small>
      )}
      {place && (
        <small>
          Place source ·{" "}
          {place.source.includes("OpenStreetMap") ? (
            <a href="https://www.openstreetmap.org/copyright">
              OpenStreetMap / Photon
            </a>
          ) : (
            place.source
          )}{" "}
          ·{" "}
          <a
            href={
              "https://www.google.com/maps/search/?api=1&query=" +
              encodeURIComponent(place.lat + "," + place.lon)
            }
            target="_blank"
            rel="noreferrer"
          >
            Open in Google Maps
          </a>
        </small>
      )}
      {catalog.isError && !street && (
        <p className="notice error" role="alert">
          {catalog.error.message}
        </p>
      )}
      {catalog.data?.stale && !street && (
        <p role="status">
          Showing the last published times retrieved. NASA could not be
          refreshed.
        </p>
      )}
      {tileError && (
        <p className="helper" role="status">
          Some map tiles could not load. Try another day or layer.
        </p>
      )}
      {!PUBLIC_DEMO && <section className="panel map-inspect" aria-label="Map questions">
        <h2>
          <Satellite size={20} />
          {street ? "Ask about the street map" : "Ask about this view"}
        </h2>
        <p className="helper">
          {street
            ? "Explore recorded road names, places and parks in the tile at the crosshair."
            : "The answer uses the dated satellite tile at the crosshair."}
        </p>
        <div className="map-prompts">
          {(street
            ? [
                "Which roads are mapped here?",
                "Are there parks nearby?",
                "What percentage is mapped as buildings and vegetation?",
                "What are the coordinates?",
              ]
            : ["What can you see?", "Is there cloud cover?"]
          ).map((q) => (
            <button
              type="button"
              key={q}
              disabled={reading || (!street && !layer)}
              onClick={() => {
                setQuestion(q);
                void inspect(q);
              }}
            >
              {q}
            </button>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void inspect(question);
          }}
        >
          <input
            id="map-question"
            aria-label={
              street
                ? "Question about the street map"
                : "Question about satellite imagery"
            }
            required
            maxLength={600}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={
              street
                ? "Ask about roads or places here…"
                : "What is visible around the map center?"
            }
          />
          <button
            className="button"
            disabled={reading || (!street && !layer) || !question.trim()}
          >
            {reading ? "Checking…" : "Ask"}
          </button>
        </form>
        {readError && <p role="alert">{readError}</p>}
        {observation && (
          <div className="map-observation" aria-live="polite">
            <img
              src={observation.tile_url}
              alt={
                street
                  ? "Street map at the crosshair"
                  : "Satellite tile used for this answer"
              }
            />
            <div>
              <small>
                {observation.layer}
                {observation.time && " · " + observation.time}
                {street && (
                  <>
                    {" "}
                    ·{" "}
                    <a
                      href="https://openfreemap.org/"
                      target="_blank"
                      rel="noreferrer"
                    >
                      OpenFreeMap
                    </a>{" "}
                    /{" "}
                    <a
                      href="https://openmaptiles.org/"
                      target="_blank"
                      rel="noreferrer"
                    >
                      OpenMapTiles
                    </a>
                  </>
                )}
              </small>
              <p>{observation.answer}</p>
              <button
                className="text-link"
                disabled={speech.muted}
                onClick={() => speech.say(observation.answer)}
              >
                <Volume2 size={15} />
                Listen
              </button>
            </div>
          </div>
        )}
      </section>}
    </div>
  );
}
