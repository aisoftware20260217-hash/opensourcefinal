export const PHOTO_CAMERA_SCALE = 0.8;
export const RELIEF_PROFILES = Object.freeze({
  soft: { strength: 40, movement: 25 },
  strong: { strength: 70, movement: 45 },
});

// Grayscale dilation: larger inverse depth means nearer. Return a new buffer so
// toggling off exactly restores the predicted/display depths. Radius is in grid pixels.
export function expandForegroundDepth(values, width, height, radius = 2) {
  if (values.length !== width * height || !Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1)
    throw new RangeError('Invalid depth grid');
  if (!Number.isInteger(radius) || radius < 0 || radius > 8) throw new RangeError('Invalid expansion radius');
  const result = Float32Array.from(values);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    let nearest = values[y * width + x];
    for (let dy = Math.max(0, y - radius); dy <= Math.min(height - 1, y + radius); dy++)
      for (let dx = Math.max(0, x - radius); dx <= Math.min(width - 1, x + radius); dx++)
        nearest = Math.max(nearest, values[dy * width + dx]);
    result[y * width + x] = nearest;
  }
  return result;
}

// Display contrast only: this is not a change to the saved model's depth values.
export function prepareDisplayDepth(values) {
  const sorted = Float32Array.from(values).sort();
  const low = sorted[Math.floor((sorted.length - 1) * .02)];
  const high = sorted[Math.floor((sorted.length - 1) * .98)];
  if (high - low < 1e-6) return new Float32Array(values.length).fill(.5);
  // Avoid inflating a narrow middle range when only a few isolated extremes exist.
  const minimum = high - low >= .15 ? low : 0, maximum = high - low >= .15 ? high : 1;
  return Float32Array.from(values, value => {
    const d = Math.max(0, Math.min(1, (value - minimum) / (maximum - minimum)));
    return d * d * (3 - 2 * d);
  });
}

// Treat the predicted values as inverse depth, rather than a shallow linear Z bump.
// A home-camera projection still reproduces the original composition at any strength.
export function reliefDistance(depth, strength) {
  const d = Math.max(0, Math.min(1, depth));
  const amount = Math.max(0, Math.min(1, strength));
  return 4 / (1 + (d - .5) * amount * 1.6);
}

export function buildRelief(width, height, depths, aspect, strength, cutEdges) {
  const count = width * height;
  const positions = new Float32Array(count * 3), uvs = new Float32Array(count * 2);
  const focal = 1 / Math.tan(35 * Math.PI / 360), cameraZ = 4;
  for (let row = 0; row < height; row++) {
    for (let col = 0; col < width; col++) {
      const i = row * width + col, u = col / (width - 1), v = row / (height - 1);
      const distance = reliefDistance(depths[i], strength);
      positions[i * 3] = (u - 0.5) * 2 * distance / focal * aspect;
      positions[i * 3 + 1] = (0.5 - v) * 2 * distance / focal;
      positions[i * 3 + 2] = cameraZ - distance;
      uvs[i * 2] = u; uvs[i * 2 + 1] = 1 - v;
    }
  }
  const indices = [];
  function triangle(a, b, c) {
    const range = Math.max(depths[a], depths[b], depths[c]) - Math.min(depths[a], depths[b], depths[c]);
    if (!cutEdges || range < 0.09 || strength === 0) indices.push(a, b, c);
  }
  for (let row = 0; row < height - 1; row++) {
    for (let col = 0; col < width - 1; col++) {
      const a = row * width + col, b = a + 1, c = a + width, d = c + 1;
      triangle(a, c, b); triangle(b, c, d);
    }
  }
  return { positions, uvs, indices };
}

// Upstream flag 1 is original data; 2/3/4/5 include synthesized/modified data.
export function originalSurfaceIndices(indices, flags) {
  const original = [];
  for (let i = 0; i < indices.length; i += 3) {
    const a = indices[i], b = indices[i + 1], c = indices[i + 2];
    if (flags[a] === 1 && flags[b] === 1 && flags[c] === 1) original.push(a, b, c);
  }
  return original;
}
