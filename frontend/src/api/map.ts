import { apiFetch, apiPost } from "./client";

export type Place = {
  name: string;
  lat: number;
  lon: number;
  source: string;
  preferredLayer?: "street";
};
export type Layer = {
  key: string;
  name: string;
  latest: string;
  start: string;
  max_zoom: number;
  template: string;
};
export type Observation = {
  answer: string;
  tile_url: string;
  time: string;
  layer: string;
};

export function findPlaces(query: string) {
  return apiFetch<Place[]>(
    "/api/map/places?q=" + encodeURIComponent(query.trim()),
  );
}

export function mapLayers() {
  return apiFetch<{ layers: Layer[]; stale: boolean }>("/api/map/layers");
}

export function observationPlace(question: string, previous?: Place) {
  const words = question
    .trim()
    .replace(/[?!.]+$/, "")
    .replace(/\s+(?:today|right now|currently)$/i, "");
  if (
    !/\b(clouds?|cloudy|visible|visibility|what (?:can|do) (?:you|we) see|what does .+ look like|can (?:you|we) see|what (?:does|is) the (?:image|imagery|satellite))\b/i.test(
      words,
    )
  )
    return;
  if (
    /\b(?:there|that (?:place|area)|this (?:place|area))$/i.test(words) &&
    previous
  )
    return previous.name;
  const match =
    words.match(
      /\b(?:over|in|near|around|above|of)\s+(.+?)(?:\s+look like|\s+show)?$/i,
    ) ||
    words.match(/^(?:is|does)\s+(.+?)\s+(?:look\s+)?cloudy$/i) ||
    words.match(/^what does\s+(.+?)\s+look like$/i);
  const location = match?.[1]?.trim();
  if (
    location &&
    !/\b(?:(?:this|that|my|the|our) (?:image|photo|library|folder|collection|scene)|my uploads)\b/i.test(
      location,
    )
  ) {
    return location;
  }
}

export async function observePlace(place: Place, question: string) {
  const daily = (await mapLayers()).layers.find((item) => item.key === "daily");
  if (!daily) throw new Error("The daily satellite layer is unavailable.");
  return apiPost<Observation>("/api/map/inspect", {
    lat: place.lat,
    lon: place.lon,
    zoom: Math.min(7, daily.max_zoom),
    layer: daily.key,
    time: daily.latest,
    question,
  });
}
