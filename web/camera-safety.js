// Bound relative parallax using observed depths, not the often-distant median.
// At movement 100, near-depth (1st percentile) parallax is at most 8% of width.
export function safeCameraScale(depths, focus, horizontalFov) {
  const sorted = Array.from(depths).filter(x => Number.isFinite(x) && x > 0).sort((a,b)=>a-b);
  if (!sorted.length || !(focus > 0)) return 0;
  const near = sorted[Math.floor((sorted.length - 1) * .01)];
  const far = sorted[Math.floor((sorted.length - 1) * .99)];
  const difference = Math.max(Math.abs(1 / near - 1 / focus), Math.abs(1 / far - 1 / focus));
  const focal = 1 / (2 * Math.tan(horizontalFov / 2));
  return Math.min(focus * .18, difference > 1e-8 ? .08 / (focal * difference) : focus * .18);
}
