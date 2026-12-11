import assert from 'node:assert/strict';
import {safeCameraScale} from '../web/camera-safety.js';
const depths = [...Array(100).fill(.34), ...Array(900).fill(20)];
const scale = safeCameraScale(depths, 20, 2*Math.atan(.5));
assert.ok(scale < .03, 'A distant median must not cause multi-meter motion near a foreground object');
assert.ok(scale * Math.abs(1/.34 - 1/20) <= .080001, 'Near/far parallax must remain bounded');
assert.equal(safeCameraScale(Array(20).fill(2), 2, Math.PI/3), .36);
assert.equal(safeCameraScale([], 2, 1), 0);
console.log('Camera parallax safety checks passed');
