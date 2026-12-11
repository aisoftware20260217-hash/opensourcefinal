import assert from 'node:assert/strict';
import { buildRelief, originalSurfaceIndices, prepareDisplayDepth, expandForegroundDepth, reliefDistance, PHOTO_CAMERA_SCALE, RELIEF_PROFILES } from '../web/geometry.js';

// Foreground expands toward larger inverse depth, without wrapping across rows
// or changing the original. Radius zero is an exact reversible baseline.
const spot = new Float32Array(25); spot[12] = 1;
const expanded = expandForegroundDepth(spot, 5, 5, 1);
assert.equal(expanded.filter(x => x === 1).length, 9);
assert.equal(expanded[0], 0);
assert.equal(spot.filter(x => x === 1).length, 1);
assert.deepEqual(expandForegroundDepth(spot, 5, 5, 0), spot);
assert.deepEqual(expandForegroundDepth(new Float32Array([1,0,0,0,0,0]),3,2,1), new Float32Array([1,1,0,1,1,0]));
assert.deepEqual(expandForegroundDepth(new Float32Array(6).fill(.5),3,2,2),new Float32Array(6).fill(.5));
assert.ok(expanded.every((x,i)=>x>=spot[i]));
assert.throws(()=>expandForegroundDepth(spot,5,5,-1),RangeError);
assert.throws(()=>expandForegroundDepth(spot,4,5,1),RangeError);

// A zero-strength map must be flat, and home projection must reproduce UVs.
const depths = new Float32Array([0, 0, 1, 1]);
const flat = buildRelief(2, 2, depths, 1.5, 0, true);
assert.equal(flat.indices.length, 6);
assert.deepEqual([flat.positions[2], flat.positions[5], flat.positions[8], flat.positions[11]], [0, 0, 0, 0]);
const relief = buildRelief(2, 2, depths, 1.5, .5, false);
const focal = 1 / Math.tan(35 * Math.PI / 360);
for (let i = 0; i < 4; i++) {
  const x = relief.positions[i * 3], y = relief.positions[i * 3 + 1], z = relief.positions[i * 3 + 2];
  const u = .5 + x * focal / (4 - z) / 3;
  const v = .5 + y * focal / (4 - z) / 2;
  assert.ok(Math.abs(u - relief.uvs[i * 2]) < 1e-6);
  assert.ok(Math.abs(v - relief.uvs[i * 2 + 1]) < 1e-6);
}
assert.equal(buildRelief(2, 2, depths, 1.5, .5, true).indices.length, 0);
assert.deepEqual(originalSurfaceIndices([0, 1, 2, 1, 2, 3], [1, 1, 1, 4]), [0, 1, 2]);
// Contrast must preserve near/far ordering and must not invent variation in a constant map.
const contrast = prepareDisplayDepth(new Float32Array([0, .1, .3, .5, .8, 1]));
assert.ok(contrast.every((d, i) => d >= 0 && d <= 1 && (i === 0 || d >= contrast[i - 1])));
assert.deepEqual([...prepareDisplayDepth(new Float32Array(9).fill(.2))], new Array(9).fill(.5));
for (const strength of [0, .4, .7, 1]) {
  for (const depth of [0, .1, .5, .9, 1]) assert.ok(reliefDistance(depth, strength) > 2 && Number.isFinite(reliefDistance(depth, strength)));
}
// Project two center-ray points with the SAME lateral camera translation.
// This checks real differential parallax, not just a stronger global image rotation.
function screenX(distance, travel) { return travel * (distance - 4) / (travel * travel + 4 * distance) * focal / 1.5; }
const oldTravel = .25 * .45;
const oldSpread = Math.abs(screenX(4 + .5 * .35 * 1.4, oldTravel) - screenX(4 - .5 * .35 * 1.4, oldTravel));
const newSpreadSameCamera = Math.abs(screenX(reliefDistance(0, .7), oldTravel) - screenX(reliefDistance(1, .7), oldTravel));
const newTravel = RELIEF_PROFILES.strong.movement / 100 * PHOTO_CAMERA_SCALE;
const newSpreadDefault = Math.abs(screenX(reliefDistance(0, .7), newTravel) - screenX(reliefDistance(1, .7), newTravel));
assert.ok(newSpreadSameCamera > oldSpread * 5);
assert.ok(newSpreadDefault > newSpreadSameCamera);
console.log(JSON.stringify({passed:true,checks:['home projection','zero relief','edge cuts','layer flags','monotonic contrast','constant map','finite camera distance','differential parallax'],synthetic_center_ray_ndc_spread:{old:oldSpread,new_same_camera:newSpreadSameCamera,new_default:newSpreadDefault}},null,2));
