import * as THREE from 'three';
import { PLYLoader } from './vendor/PLYLoader.js';
import { safeCameraScale } from './camera-safety.js';
import { buildRelief, originalSurfaceIndices, prepareDisplayDepth, expandForegroundDepth, PHOTO_CAMERA_SCALE, RELIEF_PROFILES } from './geometry.js';

const $ = id => document.getElementById(id);
const viewport = $('viewport'), host = $('canvas-host');
const staticDemo = document.body.dataset.staticDemo === 'true';
let examples = [], processing = false;
let renderer, mesh, texture, current, depthValues, gridWidth, gridHeight, photoName = '예제 사진';
let mode = 'photo', isPLY = false, loadVersion = 0, touchActive = false;
const scene = new THREE.Scene();
scene.background = new THREE.Color('#202020');
const camera = new THREE.PerspectiveCamera(35, 1, .01, 100);
camera.position.set(0, 0, 4);
const target = new THREE.Vector2(), motion = new THREE.Vector2();
let plyHome = 4, plyRadius = 1, plyCalibrated = false, plyFov = 35, plyAspect = 1, plyFocus = 1;
let repairPlate;
let plyMovementScale = 1, activeInpaintJob, simpleBackground = false;
let baselineMesh;
let activeRepairResult, sourceProtectionApplied = false;
const baselineScene = new THREE.Scene();
baselineScene.background = scene.background;

function status(message, error = false) {
  $('status').textContent = message;
  $('status').classList.toggle('error', error);
}
function busy(value) {
  processing = value;
  document.body.classList.toggle('busy', value);
  for (const id of ['photo', 'demo', 'inpaint', 'sample', 'inpaint-mode', 'protect-source']) $(id).disabled = value;
  $('inpaint').disabled = value || Boolean(current && !current.precomputed && !current.base.startsWith('/outputs/'));
  $('inpaint-mode-control').hidden = staticDemo || Boolean(current?.precomputed && !current.base.startsWith('/outputs/'));
}
function empty(title, message) {
  $('empty').hidden = false;
  $('empty').querySelector('h2').textContent = title;
  $('empty').querySelector('p').textContent = message;
}
function disposeMesh() {
  activeRepairResult = null; sourceProtectionApplied = false;
  $('protection-control').hidden = true;
  if (baselineMesh) {
    baselineScene.remove(baselineMesh);
    baselineMesh.geometry.dispose(); baselineMesh.material.dispose(); baselineMesh = null;
  }
  $('compare').checked = false; $('compare').disabled = true;
  $('layers').disabled = false;
  $('compare-labels').hidden = true;
  viewport.classList.remove('comparing', 'stacked');
  if (repairPlate) {
    scene.remove(repairPlate);
    repairPlate.geometry.dispose(); repairPlate.material.map.dispose(); repairPlate.material.dispose();
    repairPlate = null;
  }
  if (!mesh) return;
  scene.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose(); mesh = null;
}
function imageLoad(url) {
  return new Promise((resolve, reject) => {
    const image = new Image(); image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('이미지를 불러오지 못했습니다.')); image.src = url;
  });
}
function rebuild() {
  if (!depthValues || isPLY) return;
  $('strength').disabled = false;
  $('expand').disabled = false; $('expand-radius').disabled = !$('expand').checked;
  document.querySelectorAll('[data-profile]').forEach(button => { button.disabled = false; });
  $('layers-control').hidden = true;
  disposeMesh();
  const displayDepths = $('expand').checked ? expandForegroundDepth(depthValues, gridWidth, gridHeight, Number($('expand-radius').value)) : depthValues;
  const relief = buildRelief(gridWidth, gridHeight, displayDepths, current.manifest.width / current.manifest.height, Number($('strength').value) / 100, false);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(relief.positions, 3));
  geometry.setAttribute('uv', new THREE.BufferAttribute(relief.uvs, 2));
  geometry.setIndex(relief.indices);
  mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({map: texture, side: THREE.DoubleSide}));
  scene.add(mesh); resize();
}
function resize() {
  if (!renderer) return;
  const width = viewport.clientWidth, height = viewport.clientHeight;
  renderer.setSize(width, height, false); camera.aspect = width / height;
  if (!isPLY && current) {
    const aspect = current.manifest.width / current.manifest.height;
    camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(35 / 2)) * Math.max(1, aspect / camera.aspect)));
  } else if (isPLY && plyCalibrated) {
    camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(plyFov / 2)) * Math.max(1, plyAspect / camera.aspect)));
  } else camera.fov = 35;
  camera.updateProjectionMatrix();
}
function reset() {
  target.set(0, 0); motion.set(0, 0); $('auto').checked = false;
  camera.position.set(0, 0, isPLY ? plyHome : 4);
  camera.lookAt(0, 0, isPLY && plyCalibrated ? -plyFocus : 0);
}
function restorePhoto() {
  isPLY = false; camera.near = .01; camera.far = 100;
  rebuild(); reset(); $('return-photo').hidden = true;
  $('filename').textContent = photoName;
  status('사진 뷰어입니다. 보완 결과는 보완 버튼으로 다시 볼 수 있습니다.');
}
function setMode(next) {
  mode = next;
  document.querySelectorAll('[data-mode]').forEach(button => {
    const active = button.dataset.mode === mode;
    button.classList.toggle('active', active); button.setAttribute('aria-pressed', active);
  });
  const flat = mode !== 'photo';
  $('save-view').disabled = flat || !mesh;
  host.hidden = flat; $('flat').hidden = !flat || !current;
  if (flat && current) $('flat').src = current.base + (mode === 'depth' ? current.manifest.depth : current.manifest.image);
  $('view-hint').hidden = flat || !mesh;
}
async function display(result, name) {
  const version = ++loadVersion;
  const [image, depthImage] = await Promise.all([imageLoad(result.base + result.manifest.image), imageLoad(result.base + result.manifest.depth)]);
  if (version !== loadVersion) return;
  current = result; photoName = name; isPLY = false; camera.near = .01; camera.far = 100;
  if (texture) texture.dispose();
  texture = new THREE.Texture(image); texture.colorSpace = THREE.SRGBColorSpace; texture.needsUpdate = true;
  const scale = Math.min(1, 320 / Math.max(image.width, image.height));
  gridWidth = Math.max(2, Math.round(image.width * scale)); gridHeight = Math.max(2, Math.round(image.height * scale));
  const canvas = document.createElement('canvas'); canvas.width = gridWidth; canvas.height = gridHeight;
  const context = canvas.getContext('2d', {willReadFrequently: true});
  context.drawImage(depthImage, 0, 0, gridWidth, gridHeight);
  const pixels = context.getImageData(0, 0, gridWidth, gridHeight).data;
  depthValues = Float32Array.from({length: gridWidth * gridHeight}, (_, i) => pixels[i * 4] / 255);
  depthValues = prepareDisplayDepth(depthValues);
  rebuild(); reset(); setMode('photo'); $('empty').hidden = true;
  $('auto').checked = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  $('filename').textContent = name;
  $('return-photo').hidden = true;
  status('사진을 불러왔습니다.');
  if (result.failure) status(result.failure, true);
  $('attribution').hidden = !result.attribution;
  if (result.attribution) {
    $('attribution').textContent = `${result.attribution.author} · ${result.attribution.license}`;
    $('attribution').href = result.attribution.source;
  }
}
async function demo() {
  busy(true);
  try {
    const selected = examples[Number($('sample').value)];
    if (selected) await display(selected, selected.name);
    else {
      const response = await fetch('/api/demo');
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      await display(result, '기본 예제');
    }
  } catch (error) {
    status(error.message, true);
    if (!current) empty('나의 사진으로 시작하기', '오른쪽에서 사진을 선택하면 깊이를 분석합니다.');
  } finally { busy(false); }
}
async function upload(file) {
  if (!file || processing) return;
  if (file.size > 20 * 1024 * 1024) { status('사진은 20MB 이하로 선택해 주세요.', true); return; }
  busy(true); status('CPU로 깊이를 분석 중입니다. 첫 실행에는 모델 준비 시간이 추가됩니다.');
  try {
    const response = await fetch(`/api/depth?size=${$('resolution').value}`, {method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: file});
    const accepted = await response.json();
    if (!response.ok) throw new Error(accepted.error);
    let result;
    do {
      await new Promise(resolve => setTimeout(resolve, 700));
      const poll = await fetch(`/api/jobs/${accepted.job}`); result = await poll.json();
      if (!poll.ok || result.state === 'error') throw new Error(result.error || '깊이 분석에 실패했습니다.');
    } while (result.state !== 'done');
    await display(result, file.name);
  } catch (error) { status(error.message, true); }
  finally { busy(false); $('photo').value = ''; }
}
function pointer(event) {
  if (event.pointerType === 'touch' && !touchActive) return;
  $('auto').checked = false;
  const rect = viewport.getBoundingClientRect();
  target.set(THREE.MathUtils.clamp((event.clientX - rect.left) / rect.width * 2 - 1, -1, 1), THREE.MathUtils.clamp(-((event.clientY - rect.top) / rect.height * 2 - 1), -1, 1));
}
viewport.addEventListener('pointermove', pointer);
viewport.addEventListener('pointerdown', event => { touchActive = true; if (event.pointerType === 'touch') viewport.setPointerCapture(event.pointerId); pointer(event); });
viewport.addEventListener('pointerup', () => { touchActive = false; });
viewport.addEventListener('pointercancel', () => { touchActive = false; target.set(0, 0); });
viewport.addEventListener('pointerleave', () => { if (!touchActive) target.set(0, 0); });
viewport.addEventListener('keydown', event => {
  const changes = { ArrowLeft: [-.2, 0], ArrowRight: [.2, 0], ArrowUp: [0, .2], ArrowDown: [0, -.2] };
  if (!changes[event.key]) return; event.preventDefault();
  $('auto').checked = false;
  target.x = THREE.MathUtils.clamp(target.x + changes[event.key][0], -1, 1); target.y = THREE.MathUtils.clamp(target.y + changes[event.key][1], -1, 1);
});
function syncProfiles() {
  document.querySelectorAll('[data-profile]').forEach(button => {
    const profile = RELIEF_PROFILES[button.dataset.profile];
    const active = Number($('strength').value) === profile.strength && Number($('movement').value) === profile.movement;
    button.classList.toggle('active', active); button.setAttribute('aria-pressed', active);
  });
}
for (const id of ['strength', 'movement']) $(id).addEventListener('input', () => { $(id + '-value').value = $(id).value; syncProfiles(); if (id === 'strength') rebuild(); });
document.querySelectorAll('[data-profile]').forEach(button => button.addEventListener('click', () => {
  const profile = RELIEF_PROFILES[button.dataset.profile];
  for (const id of ['strength', 'movement']) { $(id).value = profile[id]; $(id + '-value').value = profile[id]; }
  syncProfiles(); rebuild(); reset();
  $('auto').checked = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}));
$('reset').addEventListener('click', reset); $('demo').addEventListener('click', demo);
$('sample').addEventListener('change', demo);
$('photo').addEventListener('change', event => upload(event.target.files[0]));
document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => { if (isPLY && current) restorePhoto(); setMode(button.dataset.mode); }));
$('return-photo').addEventListener('click', () => { restorePhoto(); setMode('photo'); });
function openPLY(buffer, name) {
    simpleBackground = false;
    const header = new TextDecoder().decode(new Uint8Array(buffer, 0, Math.min(buffer.byteLength, 2048))).split('end_header')[0];
    const comments = Object.fromEntries([...header.matchAll(/^comment (H|W|hFov|vFov) ([\d.eE+-]+)$/gm)].map(match => [match[1], Number(match[2])]));
    const loader = new PLYLoader(); loader.setCustomPropertyNameMapping({ layer: ['alpha'] });
    const geometry = loader.parse(buffer); geometry.computeBoundingBox();
    if (!geometry.getAttribute('position')?.count) throw new Error('정점이 없는 PLY 파일입니다.');
    plyCalibrated = Number.isFinite(comments.vFov) && comments.vFov > 0 && comments.vFov < Math.PI && comments.W > 0 && comments.H > 0;
    if (plyCalibrated) { plyFov = THREE.MathUtils.radToDeg(comments.vFov); plyAspect = comments.W / comments.H; }
    else { const center = geometry.boundingBox.getCenter(new THREE.Vector3()); geometry.translate(-center.x, -center.y, -center.z); }
    // Upstream inpainting uses image coordinates: x right, y down, z positive forward.
    geometry.rotateX(Math.PI); geometry.computeBoundingSphere();
    const positions = geometry.getAttribute('position');
    for (let i = 0; i < positions.array.length; i++) if (!Number.isFinite(positions.array[i])) throw new Error('PLY 좌표에 잘못된 값이 있습니다.');
    if (plyCalibrated) {
      const depths = []; for (let i = 0; i < positions.count; i++) depths.push(-positions.getZ(i));
      depths.sort((a, b) => a - b); plyFocus = Math.max(.01, depths[Math.floor(depths.length / 2)]);
      plyMovementScale = safeCameraScale(depths, plyFocus, 2 * Math.atan(Math.tan(comments.vFov / 2) * plyAspect));
    }
    const layers = geometry.getAttribute('layer');
    if (plyCalibrated && geometry.index) {
      geometry.userData.fullIndex = geometry.index.clone();
      geometry.userData.originalIndex = layers ? new THREE.Uint32BufferAttribute(originalSurfaceIndices(geometry.index.array, layers.array), 1) : geometry.index.clone();
      $('layers').checked = true; $('layers-control').hidden = false;
    } else $('layers-control').hidden = true;
    $('download-mesh').hidden = true;
    const attribute = geometry.getAttribute('color');
    if (attribute?.itemSize === 4) {
      // Upstream alpha is a layer/synthesis flag (0..5), NOT transparency.
      const rgb = new Float32Array(attribute.count * 3);
      for (let i = 0; i < attribute.count; i++) { rgb[i * 3] = attribute.getX(i); rgb[i * 3 + 1] = attribute.getY(i); rgb[i * 3 + 2] = attribute.getZ(i); }
      geometry.setAttribute('color', new THREE.BufferAttribute(rgb, 3));
    }
    const colors = geometry.hasAttribute('color');
    let material;
    if (geometry.index) material = new THREE.MeshBasicMaterial({ vertexColors: colors, color: colors ? 0xffffff : 0xa7efbb, side: THREE.DoubleSide });
    else material = new THREE.PointsMaterial({ vertexColors: colors, color: colors ? 0xffffff : 0xa7efbb, size: 0.005 });
    disposeMesh(); isPLY = true;
    mesh = geometry.index ? new THREE.Mesh(geometry, material) : new THREE.Points(geometry, material); scene.add(mesh);
    plyRadius = Math.max(geometry.boundingSphere.radius, 0.001); plyHome = plyCalibrated ? 0 : plyRadius / Math.sin(THREE.MathUtils.degToRad(17.5)) * 1.1;
    camera.near = .001; camera.far = Math.max(100, plyRadius * 10); resize(); reset();
    setMode('photo'); $('empty').hidden = true; $('view-hint').hidden = false; $('return-photo').hidden = !current;
    $('strength').disabled = true;
    $('expand').disabled = true; $('expand-radius').disabled = true;
    document.querySelectorAll('[data-profile]').forEach(button => { button.disabled = true; });
    $('filename').textContent = name;
    updateSurface();
    status(plyCalibrated ? '보완 메시를 불러왔습니다. 생성 시 카메라 정보를 사용합니다.' : 'PLY 메시를 불러왔습니다. 카메라는 자동으로 맞춘 미리보기입니다.');
}
function comparisonLabel() {
  const protection = activeRepairResult?.raw_mesh ? (sourceProtectionApplied ? ' · 보호 켬' : ' · 보호 끔') : '';
  return `보완 후 · ${simpleBackground ? '간단 배경' : 'AI 배경'}${protection}`;
}
function updateSurface() {
  if (!isPLY || !mesh?.geometry.userData.fullIndex) return;
  const geometry = mesh.geometry;
  if (repairPlate) repairPlate.visible = $('layers').checked;
  const index = $('layers').checked ? geometry.userData.fullIndex : geometry.userData.originalIndex;
  geometry.setIndex(index);
  $('compare-labels').children[1].textContent = comparisonLabel();
}
$('layers').addEventListener('change', updateSurface);
$('expand').addEventListener('change', rebuild);
$('expand-radius').addEventListener('change', rebuild);
$('movement').addEventListener('change', updateSurface);

async function showInpainting(result) {
  const protectedSurface = Boolean(result.raw_mesh && $('protect-source').checked);
  const meshUrl = result.raw_mesh && !protectedSurface ? result.raw_mesh : result.mesh;
  const meshResponse = await fetch(meshUrl);
  if (!meshResponse.ok) throw new Error('결과 메시를 찾을 수 없습니다.');
  const buffer = await meshResponse.arrayBuffer();
  const plateTexture = result.plate ? await new THREE.TextureLoader().loadAsync(result.plate) : null;
  openPLY(buffer, photoName);
  activeRepairResult = result; sourceProtectionApplied = protectedSurface;
  $('protection-control').hidden = !result.raw_mesh || Boolean(result.fallback);
  simpleBackground = Boolean(result.fallback);
  $('compare-labels').children[1].textContent = simpleBackground ? '보완 후 · 간단 배경' : '보완 후 · AI 배경';
  if (result.baseline) {
    const response = await fetch(result.baseline);
    if (!response.ok) throw new Error('비교용 기본 메시를 불러오지 못했습니다.');
    const geometry = new PLYLoader().parse(await response.arrayBuffer());
    geometry.rotateX(Math.PI);
    const colors = geometry.getAttribute('color');
    if (colors.itemSize === 4) {
      const rgb = new Float32Array(colors.count * 3);
      for (let i = 0; i < colors.count; i++) {
        rgb[i * 3] = colors.getX(i); rgb[i * 3 + 1] = colors.getY(i); rgb[i * 3 + 2] = colors.getZ(i);
      }
      geometry.setAttribute('color', new THREE.BufferAttribute(rgb, 3));
    }
    baselineMesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({vertexColors: true, side: THREE.DoubleSide}));
    baselineScene.add(baselineMesh);
    const positions = geometry.getAttribute('position');
    const depths = Array.from({length: positions.count}, (_, i) => -positions.getZ(i)).sort((a, b) => a - b);
    plyFocus = depths[Math.floor(depths.length / 2)];
    const horizontalFov = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(plyFov / 2)) * plyAspect);
    plyMovementScale = safeCameraScale(depths, plyFocus, horizontalFov);
    $('compare').disabled = false;
    reset();
  }
  if (plateTexture) {
    plateTexture.colorSpace = THREE.SRGBColorSpace;
    const distance = Math.max(25, -mesh.geometry.boundingBox.min.z * 1.05);
    const height = 2 * distance * Math.tan(THREE.MathUtils.degToRad(plyFov / 2));
    repairPlate = new THREE.Mesh(new THREE.PlaneGeometry(height * plyAspect, height), new THREE.MeshBasicMaterial({map: plateTexture, depthWrite: false}));
    repairPlate.position.z = -distance;
    repairPlate.renderOrder = -1;
    scene.add(repairPlate);
    camera.far = Math.max(camera.far, distance * 2);
    camera.updateProjectionMatrix();
  }
  $('download-mesh').href = meshUrl;
  $('download-mesh').hidden = false;
  updateSurface();
  if (result.fallback) status(result.requested_simple ? '간단 배경 보완을 적용했습니다. AI 모델을 사용하지 않고 단일 배경층을 채웁니다.' : 'AI 보완이 시간 제한을 넘어 간단 배경 보완을 적용했습니다. 단일 배경층을 사용하므로 품질이 다릅니다.');
  else status(result.retried ? '표준 보완이 오래 걸려 224 해상도로 재시도한 결과입니다. 이동 폭은 사진 깊이에 맞춰 조절됩니다.' : '보완 결과를 불러왔습니다. 이동 폭은 사진 깊이에 맞춰 조절됩니다.');
}
$('protect-source').addEventListener('change', async () => {
  if (processing || !activeRepairResult) return;
  const result = activeRepairResult;
  const comparing = $('compare').checked;
  const oldMotion = motion.clone(), oldTarget = target.clone(), automatic = $('auto').checked;
  busy(true);
  try {
    await showInpainting(result);
    motion.copy(oldMotion); target.copy(oldTarget); $('auto').checked = automatic;
    if (comparing && !$('compare').disabled) {
      $('compare').checked = true;
      $('compare').dispatchEvent(new Event('change'));
    }
    status(sourceProtectionApplied ? '원본 보호 적용 결과입니다. 같은 AI 보완 결과에서 보호 처리를 추가했습니다.' : '원본 보호 미적용 결과입니다. AI 보완이 원래 표면을 바꾼 부분도 표시합니다.');
  } catch (error) { $('protect-source').checked = !$('protect-source').checked; status(error.message, true); }
  finally { busy(false); }
});
$('compare').addEventListener('change', () => {
  const comparing = $('compare').checked;
  $('compare-labels').hidden = !comparing;
  viewport.classList.toggle('comparing', comparing);
  $('layers').disabled = comparing;
  updateSurface();
});
function renderView() {
  if (!$('compare').checked || !baselineMesh) {
    renderer.render(scene, camera);
    return;
  }
  const size = renderer.getSize(new THREE.Vector2());
  const stacked = size.x < 600;
  viewport.classList.toggle('stacked', stacked);
  $('compare-labels').classList.toggle('stacked', stacked);
  const aspect = camera.aspect, fov = camera.fov;
  const panelWidth = stacked ? size.x : size.x / 2;
  const panelHeight = stacked ? size.y / 2 : size.y;
  camera.aspect = panelWidth / panelHeight;
  camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(plyFov / 2)) * Math.max(1, plyAspect / camera.aspect)));
  camera.updateProjectionMatrix();
  const index = mesh.geometry.index;
  const plateVisible = repairPlate?.visible;
  if (repairPlate) repairPlate.visible = true;
  renderer.setScissorTest(true);
  for (let panel = 0; panel < 2; panel++) {
    const x = stacked ? 0 : panel * panelWidth;
    const y = stacked ? size.y - (panel + 1) * panelHeight : 0;
    renderer.setViewport(x, y, panelWidth, panelHeight);
    renderer.setScissor(x, y, panelWidth, panelHeight);
    mesh.geometry.setIndex(mesh.geometry.userData.fullIndex);
    renderer.render(panel === 0 ? baselineScene : scene, camera);
  }
  renderer.setScissorTest(false); renderer.setViewport(0, 0, size.x, size.y);
  mesh.geometry.setIndex(index);
  if (repairPlate) repairPlate.visible = plateVisible;
  camera.aspect = aspect; camera.fov = fov; camera.updateProjectionMatrix();
}
$('save-view').addEventListener('click', () => {
  if (!renderer || !mesh || mode !== 'photo') return;
  renderView();
  const canvas = document.createElement('canvas');
  canvas.width = renderer.domElement.width; canvas.height = renderer.domElement.height + 64;
  const context = canvas.getContext('2d');
  context.fillStyle = '#10151d'; context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = 'white'; context.font = '20px "Malgun Gothic",sans-serif';
  context.fillText($('compare').checked ? 'Photo3D · 동일 시점 비교' : photoName, 16, 28);
  context.drawImage(renderer.domElement, 0, 64);
  if ($('compare').checked) {
    const stacked = viewport.classList.contains('stacked');
    context.font = `${Math.max(12, Math.min(20, canvas.width / (stacked ? 30 : 80)))}px "Malgun Gothic",sans-serif`;
    ['보완 전', comparisonLabel()].forEach((label, index) => {
      const x = stacked ? 12 : index * canvas.width / 2 + 12;
      const y = stacked ? 90 + index * renderer.domElement.height / 2 : 54;
      context.fillStyle = '#10151d'; context.fillRect(x - 4, y - 22, context.measureText(label).width + 8, 28);
      context.fillStyle = 'white'; context.fillText(label, x, y);
    });
  }
  canvas.toBlob(blob => {
    if (!blob) { status('화면 저장에 실패했습니다.', true); return; }
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a'); link.href = url; link.download = 'photo3d-view.png'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, 'image/png');
});
$('inpaint').addEventListener('click', async () => {
  if (processing) return;
  if (!current) { status('먼저 사진을 선택해 주세요.', true); return; }
  const useCached = current.precomputed && (!current.base.startsWith('/outputs/') || current.precomputedMode === $('inpaint-mode').value);
  busy(true);
  status(useCached ? '저장된 보완 결과를 불러오는 중입니다.' : '가려진 영역을 CPU로 보완 중입니다. 완료될 때까지 잠시 기다려 주세요.');
  try {
    if (useCached) {
      await showInpainting(current.precomputed);
      return;
    }
    const response = await fetch('/api/inpaint', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source: current.base.split('/')[2], mode: $('inpaint-mode').value }) });
    const accepted = await response.json(); if (!response.ok) throw new Error(accepted.error);
    activeInpaintJob = accepted.job; $('cancel-inpaint').hidden = false;
    let result;
    do {
      await new Promise(resolve => setTimeout(resolve, 1000));
      const poll = await fetch(`/api/jobs/${accepted.job}`); result = await poll.json();
      if (!poll.ok || result.state === 'error') throw new Error(result.error || '보완 처리에 실패했습니다.');
      if (result.state === 'running') status(`${result.phase === 'simple_background' ? 'AI 보완 시간 제한으로 간단 배경 보완을 만드는 중입니다.' : result.phase === 'retry_fast' ? '시간이 오래 걸려 낮은 해상도로 다시 보완 중입니다.' : '배경을 보완 중입니다.'} ${result.elapsed_seconds ?? 0}초 경과 · ${result.size ?? 320} 해상도`);
    } while (result.state !== 'done');
    current.precomputed = result;
    current.precomputedMode = $('inpaint-mode').value;
    await showInpainting(result);
  } catch (error) { status(error.message, true); }
  finally { activeInpaintJob = null; $('cancel-inpaint').hidden = true; busy(false); }
});
$('cancel-inpaint').addEventListener('click', async () => {
  if (!activeInpaintJob) return;
  try {
    const response = await fetch(`/api/cancel/${activeInpaintJob}`, {method:'POST'});
    if (!response.ok) throw new Error('중단 요청에 실패했습니다.');
    status('보완 작업을 중단하는 중입니다.');
  } catch (error) { status(error.message, true); }
});
try {
  renderer = new THREE.WebGLRenderer({ antialias: true }); renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5)); renderer.outputColorSpace = THREE.SRGBColorSpace;
  host.appendChild(renderer.domElement); new ResizeObserver(resize).observe(viewport);
  renderer.domElement.addEventListener('webglcontextlost', event => { event.preventDefault(); status('그래픽 연결이 끊겼습니다. 페이지를 새로고침해 주세요.', true); });
  renderer.setAnimationLoop(time => {
    if (document.hidden || mode !== 'photo') return;
    if ($('auto').checked) target.set(Math.sin(time * .00035) * .7, Math.cos(time * .00025) * .25);
    motion.lerp(target, .075);
    const range = Number($('movement').value) / 100;
    const scale = isPLY ? (plyCalibrated ? plyMovementScale : plyRadius * .3) : PHOTO_CAMERA_SCALE;
    camera.position.set(motion.x * range * scale, motion.y * range * scale, isPLY ? plyHome : 4);
    camera.lookAt(0, 0, isPLY && plyCalibrated ? -plyFocus : 0); renderView();
  });
  try {
    const response = await fetch(staticDemo ? './demo.json' : '/api/examples');
    if (response.ok) examples = await response.json();
    for (const [index, example] of examples.entries()) {
      const option = document.createElement('option');
      option.value = index; option.textContent = example.name;
      $('sample').appendChild(option);
    }
    $('sample-control').hidden = !examples.length;
    const qualityReport = examples.find(example => example.quality_report)?.quality_report;
    $('quality-link').hidden = !qualityReport;
    if (qualityReport) $('quality-link').href = qualityReport;
  } catch { status('예제 목록을 불러오지 못했습니다. 사진을 직접 선택할 수 있습니다.', true); }
  if (staticDemo) {
    $('inpaint-mode-control').hidden = true;
    $('upload-control').hidden = true;
    $('local-badge').textContent = '데모';
    $('inpaint').textContent = '보완 결과 열기';
    $('inpaint-help').textContent = '물체 뒤에서 드러나는 영역을 채운 예제 결과를 불러옵니다. 실제로 촬영된 배경과 다를 수 있습니다.';
    $('demo-notice').hidden = false;
  }
  await demo();
} catch (error) { empty('WebGL을 시작할 수 없습니다', 'WebGL 2를 지원하는 브라우저에서 다시 열어 주세요.'); status(error.message, true); }
