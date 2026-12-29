export type Stats = {
  frames: number; detections: number; occluded: number; classified: number;
  confidenceSum: number; fpsSum: number; peakPeople: number;
  counts: Record<string, number>;
  timeline: { second: number; people: number; counts: Record<string, number> }[];
};
export type Session = {
  id: string; name: string; source: string; status: string;
  createdAt: string; endedAt: string | null; stats: Stats;
};
export type Prediction = {
  width: number; height: number; fps: number; stats: Stats;
  people: { id: number; box: number[]; points: Record<string, number[]>;
    occlusion: string; label: string | null; confidence: number | null }[];
};
export const labels = ["attentive", "distracted", "hand_raising", "writing"];
export const title = (s: string) => s.replaceAll("_", " ").replace(/^./, x => x.toUpperCase());
export const average = (sum: number, n: number) => n ? sum / n : 0;
export function metrics(s?: Stats) {
  return {
    "Peak people": s?.peakPeople ?? 0,
    "Person detections": s?.detections ?? 0,
    "Occlusion frequency": (100 * average(s?.occluded ?? 0, s?.detections ?? 0)).toFixed(1) + "%",
    "Mean confidence": (100 * average(s?.confidenceSum ?? 0, s?.classified ?? 0)).toFixed(1) + "%",
    "Processing FPS": average(s?.fpsSum ?? 0, s?.frames ?? 0).toFixed(1),
    "Processed frames": s?.frames ?? 0,
  };
}
