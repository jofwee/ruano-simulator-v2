"use strict";

const get = id => document.getElementById(id);
const canvas = get("map");
const ctx = canvas.getContext("2d");
const state = {
  mode: "2d", clock: 0, playing: false, zoom: 1, yaw: -0.36,
  tilt: 0.66, fitYaw: -0.36, fitTilt: 0.66, floor: 1, rotateTool: false,
  pan: [0, 0], records: [], selection: null, dirty: true, pendingFocus: null,
  rendered: null, // the zoom and pan the cached building picture was drawn with
  signs: true, // draw the guidance arrows of runs that saved them
};
const MIN_ZOOM = .5, MAX_ZOOM = 14;
const $timeline = get("timeline");
let geometry, walkAreas = {floors: {}, stairs: []}, run, transform, depthOf, recorder, recordedUrl;
let loadVersion = 0;

async function request(url, settings) {
  const response = await fetch(url, settings);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

// 45.2 s under a minute, then minutes:seconds (632.32 s is 10:32.3)
function seconds(time) {
  const total = Number(time);
  if (!Number.isFinite(total)) return "—";
  if (total < 59.95) return total.toFixed(1) + " s";
  const minutes = Math.floor(total / 60);
  return minutes + ":" + (total - minutes * 60).toFixed(1).padStart(4, "0");
}

function notice(message = "") {
  get("notice").textContent = message;
}

function listRuns() {
  const shown = state.records;
  get("run-count").textContent = shown.length;
  const elements = shown.map(record => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.textContent = record.title;
    if (record.id === state.selection) button.setAttribute("aria-current", "true");
    const meta = document.createElement("small");
    meta.textContent = record.status === "completed" ? "Everyone out at " + seconds(record.arrival_time_s)
      : record.status[0].toUpperCase() + record.status.slice(1);
    button.append(meta);
    button.addEventListener("click", () => selectRun(record.id).catch(error => notice(error.message)));
    item.append(button);
    return item;
  });
  get("run-list").replaceChildren(...elements);
}

async function selectRun(id) {
  if (recorder?.state === "recording") recorder.stop();
  const version = ++loadVersion;
  state.selection = id;
  listRuns();
  const record = state.records.find(item => item.id === id);
  if (record) get("run-title").textContent = record.title;
  get("run-status").textContent = "Loading the replay…";
  notice(record?.title?.match(/\d{3,}\s*people/) ? "Loading the replay. A big crowd takes a few seconds." : "");
  const result = await request("/api/runs/" + id);
  if (version !== loadVersion) return;
  const playable = (result.status === "completed" || result.status === "incomplete") && result.walkers?.length;
  run = playable ? result : null;
  state.clock = 0;
  state.playing = false;
  get("signs").hidden = !run?.signs;
  get("run-title").textContent = result.title;
  get("run-status").textContent = playable
    ? `Crowd evacuation · ${run.walkers.length.toLocaleString("en-US")} people` + (run.status === "incomplete" ? " · incomplete" : "")
    : "This file has no replay";
  crowdKey();
  setFloor(state.mode === "3d" ? 0 : 2);
  state.zoom = 1;
  state.pan = [0, 0];
  state.pendingFocus = run?.focus_xy_m ? {x: run.focus_xy_m[0], y: run.focus_xy_m[1], zoom: 5} : null;
  state.dirty = true;
  for (const key of ["play", "record", "timeline"]) get(key).disabled = !playable;
  const duration = run?.duration_s ?? run?.arrival_time_s ?? 0;
  $timeline.max = duration;
  get("duration").textContent = playable ? seconds(duration) : "—";
  for (const [idSuffix, kind] of [["results-csv", "results"], ["events-csv", "events"]]) {
    const link = get(idSuffix);
    if (playable) link.href = "/api/runs/" + id + "/" + kind + ".csv";
    else link.removeAttribute("href");
  }
  prepareStats();
  notice(result.message || "");
  draw();
}

// 3D, all floors: look from a little lower down, so the see-through floors spread apart on screen; one floor: higher up.
const ALL_FLOORS_TILT = .5, ONE_FLOOR_TILT = .66;

function setFloor(number) {
  const wasAll = state.floor === 0;
  state.floor = number;
  if (state.mode === "3d" && wasAll !== (number === 0)) {
    state.tilt = state.fitTilt = number === 0 ? ALL_FLOORS_TILT : ONE_FLOOR_TILT;
    state.fitYaw = state.yaw;
    state.zoom = 1;
    state.pan = [0, 0];
  }
  for (const button of get("floors").children) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.floor) === number));
  }
  state.dirty = true;
  if (geometry) draw();
}

function crossSection(triangle, z) {
  const points = [];
  for (let i = 0; i < 3; i++) {
    const a = triangle[i], b = triangle[(i + 1) % 3];
    if (a[2] === z) points.push(a);
    if ((a[2] < z && b[2] > z) || (a[2] > z && b[2] < z)) {
      const ratio = (z - a[2]) / (b[2] - a[2]);
      points.push([a[0] + ratio * (b[0] - a[0]), a[1] + ratio * (b[1] - a[1]), z]);
    }
  }
  return points.length === 2 ? points : null;
}

function drawShape(context, points, close = false) {
  context.beginPath();
  addShape(context, points, close);
}

function addShape(context, points, close) {
  context.moveTo(points[0][0], points[0][1]);
  for (const point of points.slice(1)) context.lineTo(point[0], point[1]);
  if (close) context.closePath();
}

function stairConnections(floor) {
  return (geometry?.treads || []).filter(item => item.between_floors.includes(floor) && item.tread_candidates.length);
}

function stairCentre(id, floor) {
  const connections = stairConnections(floor).filter(item => item.staircase === id);
  const centres = connections.flatMap(item => floorTreads(item, floor).map(tread => tread.center_xy_m));
  if (!centres.length) return null;
  const middle = axis => (Math.min(...centres.map(p => p[axis])) + Math.max(...centres.map(p => p[axis]))) / 2;
  return {x: middle(0), y: middle(1)};
}

function clipAtHeight(points, height, keepBelow) {
  const clipped = [];
  const inside = p => keepBelow ? p[2] <= height : p[2] >= height;
  for (let i = 0; i < points.length; i++) {
    const a = points[i], b = points[(i + 1) % points.length];
    if (inside(a)) clipped.push(a);
    if (inside(a) !== inside(b)) {
      const t = (height - a[2]) / (b[2] - a[2]);
      clipped.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, height]);
    }
  }
  return clipped;
}

function treadSurface(tread) {
  const [x, y] = tread.center_xy_m;
  const z = tread.elevation_m;
  const half = tread.mesh_width_m / 2, depth = tread.depth_m / 2;
  const [u, v] = tread.run_axis === 0 ? [depth, half] : [half, depth];
  return [[x-u, y-v, z], [x+u, y-v, z], [x+u, y+v, z], [x-u, y+v, z]];
}

function stairSplit(connection) {
  const landing = (geometry.landings || []).find(item =>
    item.staircase === connection.staircase && item.between_floors[1] === connection.between_floors[1]);
  const [lower, upper] = connection.between_floors.map(floor =>
    geometry.floors.find(level => level.floor === floor).candidate_slab_top_z_m);
  return landing?.longest_internal_flat_band?.elevation_m ?? (lower + upper) / 2;
}

function onLowerFlight(elevation, split) {
  return elevation <= split + .025;
}

function floorTreads(connection, floor) {
  const [lower, upper] = connection.between_floors;
  if (floor !== lower && floor !== upper) return [];
  const split = stairSplit(connection);
  return connection.tread_candidates.filter(tread =>
    (onLowerFlight(tread.elevation_m, split) ? lower : upper) === floor);
}

function floorLandingSurfaces(floor) {
  return (geometry.landings || []).filter(landing => landing.between_floors.includes(floor))
    .flatMap(landing => cached("landing " + landing.staircase + " " + landing.between_floors, () => landingFaces(landing)));
}

// The measured landing, as rectangles. For the rear-middle stair between floors 3-4 and 4-5 the measurement found
// only a 0.27 m strip (0.4 m²), so people crossing the landing stood on nothing in the replay. There the model's own
// flat surfaces within 0.35 m of that height and next to the stair (the landing is stepped) are drawn too, at the
// walked height.
function landingFaces(landing) {
  const band = landing.longest_internal_flat_band, faces = [];
  if (!band) return faces;
  const z = band.elevation_m;
  let measured = 0;
  for (const surface of band.source_surfaces || []) {
    const [x0, y0, x1, y1] = surface.bounds_xy_m;
    const area = (x1 - x0) * (y1 - y0);
    if (area <= 0 || Math.abs(surface.area_m2 - area) > area * .01) continue;
    measured += area;
    faces.push([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]]);
  }
  if (measured >= 1) return faces;
  const connection = (geometry.treads || []).find(item => item.staircase === landing.staircase &&
    String(item.between_floors) === String(landing.between_floors));
  if (!connection?.tread_candidates.length) return faces;
  const box = stairBox(connection, 2.5);
  for (const [, triangle] of geometry.triangles) {
    const heights = triangle.map(point => point[2]);
    if (Math.max(...heights) - Math.min(...heights) > .02 || Math.abs(heights[0] - z) > .35) continue;
    if (!triangle.every(([x, y]) => x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3])) continue;
    faces.push(triangle.map(([x, y]) => [x, y, z]));
  }
  return faces;
}

function floorHeight(number) {
  return geometry.floors.find(item => item.floor === number)?.candidate_slab_top_z_m;
}

// A person on a stair belongs to the floor whose half of the stair they are on:
// the upper flight to the upper floor, the lower flight to the floor below.
function crowdDisplayFloor(walker, floor, height, x, y) {
  const upper = floorHeight(floor), lower = floorHeight(floor - 1);
  if (upper === undefined || height >= upper - .06 || lower === undefined) return floor;
  return height < splitNear(floor, x, y, (upper + lower) / 2) ? floor - 1 : floor;
}

// The height where a stair's flights change floors (its landing), for the stair at (x, y) that ends on `floor`.
function splitNear(floor, x, y, fallback) {
  const boxes = cached("stair-boxes", () => (geometry?.treads || []).filter(item => item.tread_candidates.length)
    .map(connection => ({connection, box: stairBox(connection), split: stairSplit(connection)})));
  const hit = boxes.find(({connection, box}) => connection.between_floors[1] === floor &&
    x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3]);
  return hit ? hit.split : fallback;
}

function stairBox(connection, margin = 3) {        // the treads' extent on the plan, widened by `margin` metres
  const xs = [], ys = [];
  for (const tread of connection.tread_candidates) {
    const [x, y] = tread.center_xy_m, reach = Math.max(tread.mesh_width_m, tread.depth_m) / 2;
    xs.push(x - reach, x + reach);
    ys.push(y - reach, y + reach);
  }
  return [Math.min(...xs) - margin, Math.min(...ys) - margin, Math.max(...xs) + margin, Math.max(...ys) + margin];
}

function isIncomingRiser(face, line, treads) {
  if (!treads.length) return false;
  const heights = face.map(point => point[2]);
  if (Math.max(...heights) - Math.min(...heights) > .35) return false;
  return treads.some(tread => {
    const along = tread.run_axis;
    const across = 1 - along;
    const [first, last] = line;
    const centre = tread.center_xy_m;
    return Math.abs(first[along] - last[along]) < .02 &&
      Math.abs(first[along] - centre[along]) <= tread.depth_m / 2 + .02 &&
      line.every(point => Math.abs(point[across] - centre[across]) <= tread.mesh_width_m / 2 + .03);
  });
}

let depthRenderer;

// The 3D building is drawn by the graphics card. Each floor's faces are sent to it once, in metres; the camera
// (the same sums as `raw` and `transform` in renderBuilding) runs in the vertex shader, so turning or zooming the
// view sends only a few numbers instead of placing about 35,000 corners in JavaScript.
function createDepthRenderer() {
  const surface = document.createElement("canvas");
  const gl = surface.getContext("webgl", {depth: true});
  if (!gl) return null;

  const program = gl.createProgram();
  const sources = [
    [gl.VERTEX_SHADER, `
      attribute vec3 position;
      attribute vec3 colour;
      uniform vec3 centre;
      uniform vec4 turn;        // cos and sin of the yaw, sin and cos of the tilt
      uniform vec4 screen;      // width, height, pan x, pan y (CSS pixels)
      attribute vec2 kind;      // what the face is (0 floor, 1 wall, 2 stair or landing), and its floor's height
      uniform vec3 scaling;     // pixels per metre, unused, depth range
      varying vec3 faceColour;
      varying vec3 place;       // distance away from the viewer, height above its floor, kind
      void main() {
        float dx = position.x - centre.x, dy = position.y - centre.y, dz = position.z - centre.z;
        float away = turn.y * dx + turn.x * dy;
        float x = screen.x / 2.0 + (turn.x * dx - turn.y * dy) * scaling.x + screen.z;
        float y = screen.y / 2.0 + (-away * turn.z - dz * turn.w) * scaling.x + screen.w;
        float depth = -away * turn.w + dz * turn.z;
        gl_Position = vec4(2.0 * x / screen.x - 1.0, 1.0 - 2.0 * y / screen.y, -depth / scaling.z, 1.0);
        faceColour = colour;
        place = vec3(away, position.z - kind.y, kind.x);
      }`],
    [gl.FRAGMENT_SHADER, `
      precision mediump float;
      varying vec3 faceColour;
      varying vec3 place;
      uniform float see;        // 1: everything see-through ("All"), 0: solid (one floor)
      void main() {
        float alpha = see < 0.5 ? 1.0 : place.z < 0.5 ? 0.28 : place.z < 1.5 ? 0.45 : 0.75;   // floor, wall, stair
        gl_FragColor = vec4(faceColour * alpha, alpha);
      }`],
  ];
  for (const [type, source] of sources) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  const uniform = name => gl.getUniformLocation(program, name);
  surface.addEventListener("webglcontextlost", event => {
    event.preventDefault();
    state.dirty = true;
    draw();
  });
  surface.addEventListener("webglcontextrestored", () => {
    depthRenderer = undefined;
    state.dirty = true;
    draw();
  });
  return {surface, gl, program, buffers: new Map(),
          position: gl.getAttribLocation(program, "position"), colour: gl.getAttribLocation(program, "colour"),
          kind: gl.getAttribLocation(program, "kind"),
          centre: uniform("centre"), turn: uniform("turn"), screen: uniform("screen"), scaling: uniform("scaling"),
          see: uniform("see")};
}

function floorBuffer(renderer, floor, faces) {
  if (!renderer.buffers.has(floor)) {
    const vertices = [];
    const base = floorHeight(floor);
    for (const {face, fill, kind} of faces) {
      const rgb = Number.parseInt(fill.slice(1), 16);
      const red = (rgb >> 16) / 255, green = ((rgb >> 8) & 255) / 255, blue = (rgb & 255) / 255;
      // Clipping preserves convexity, so a fan also covers clipped wall faces.
      for (let i = 1; i < face.length - 1; i++) {
        for (const [x, y, z] of [face[0], face[i], face[i + 1]]) vertices.push(x, y, z, red, green, blue, kind, base);
      }
    }
    const buffer = renderer.gl.createBuffer();
    renderer.gl.bindBuffer(renderer.gl.ARRAY_BUFFER, buffer);
    renderer.gl.bufferData(renderer.gl.ARRAY_BUFFER, new Float32Array(vertices), renderer.gl.STATIC_DRAW);
    renderer.buffers.set(floor, {buffer, count: vertices.length / 8});
  }
  return renderer.buffers.get(floor);
}

function drawDepthFaces(faces, floor, width, height, depthRange, target) {
  if (depthRenderer === undefined) depthRenderer = createDepthRenderer();
  if (!depthRenderer || depthRenderer.gl.isContextLost()) return false;
  const renderer = depthRenderer, {surface, gl} = renderer;
  const pixelWidth = Math.round(width * pixelRatio()), pixelHeight = Math.round(height * pixelRatio());
  if (surface.width !== pixelWidth) surface.width = pixelWidth;
  if (surface.height !== pixelHeight) surface.height = pixelHeight;
  gl.viewport(0, 0, pixelWidth, pixelHeight);
  gl.clearColor(0, 0, 0, 0);
  gl.depthMask(true);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.depthFunc(gl.LEQUAL);
  gl.useProgram(renderer.program);
  const {buffer, count} = floorBuffer(renderer, floor, faces);
  gl.uniform3f(renderer.centre, ...camera.centre);
  gl.uniform4f(renderer.turn, camera.cos, camera.sin, camera.tilt, camera.rise);
  gl.uniform4f(renderer.screen, width, height, state.pan[0], state.pan[1]);
  gl.uniform3f(renderer.scaling, fitScale * state.zoom, 0, depthRange);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  for (const [attribute, size, offset] of [[renderer.position, 3, 0], [renderer.colour, 3, 12], [renderer.kind, 2, 24]]) {
    gl.enableVertexAttribArray(attribute);
    gl.vertexAttribPointer(attribute, size, gl.FLOAT, false, 32, offset);
  }
  // "All": every floor at its real height and see-through, so the floors below and the people on them show.
  const see = state.floor === 0;
  gl.uniform1f(renderer.see, see ? 1 : 0);
  if (see) {
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.depthMask(false);
  }
  gl.drawArrays(gl.TRIANGLES, 0, count);
  gl.depthMask(true);
  gl.disable(gl.BLEND);
  target.drawImage(surface, 0, 0, width, height);
  return true;
}

const shapeCache = new Map();
function cached(key, build) {
  if (!shapeCache.has(key)) shapeCache.set(key, build());
  return shapeCache.get(key);
}

function pixelRatio() {
  return Math.min(window.devicePixelRatio || 1, 2);
}

// The building is drawn once per floor into its own picture and reused every frame; while the view is dragged or
// zoomed the pictures are only moved and stretched (redrawing 12,000 faces took 65 to 80 ms a frame).
const layers = new Map();
const REDRAW_WHILE_MOVING_MS = 250;
let fitScale = 1, camera;

function layer(floor) {
  if (!layers.has(floor)) {
    const surface = document.createElement("canvas");
    layers.set(floor, {surface, context: surface.getContext("2d")});
  }
  return layers.get(floor);
}

// One floor in 3D at its real height: its slab, a low cut of its walls (outlines), its landings and its treads.
function floorFaces(floor) {
  return cached("3d" + floor, () => {
    const z = floorHeight(floor), top = z + .62, list = [];
    const addFace = (face, fill, kind) => { if (face.length >= 3) list.push({face, fill, kind}); };
    for (const [, triangle] of geometry.triangles) {
      const elevations = triangle.map(point => point[2]);
      const low = Math.min(...elevations), high = Math.max(...elevations);
      if (high < z - .20 || low > top) continue;
      const flat = high - low < .03;
      if (flat && high > z + .08) continue;        // keep the floor surface and a short wall cutaway
      addFace(clipAtHeight(clipAtHeight(triangle, z - .20, false), top, true), flat ? "#3d3d41" : "#8a8a8f", flat ? 0 : 1);
    }
    for (const landing of floorLandingSurfaces(floor)) addFace(landing, landing[0][2] < z ? "#4a4a4f" : "#68686d", 2);
    for (const tread of stairConnections(floor).flatMap(connection => floorTreads(connection, floor))) {
      addFace(treadSurface(tread), tread.elevation_m < z - .025 ? "#75757a" : "#a8a8ad", 2);
    }
    return list;
  });
}

// One floor in 2D: the slab, the walked areas, the stairs (solid lines: the flight up to the floor above;
// dashed: the flight down to the floor below) and the walls.
function drawPlan(context, floor) {
  const level = geometry.floors.find(item => item.floor === floor);
  const z = level.candidate_slab_top_z_m;
  const treads = stairConnections(floor).flatMap(connection => floorTreads(connection, floor));
  const landings = floorLandingSurfaces(floor);
  const at = point => transform(point, floor);
  const plan = cached("2d" + floor, () => {
    const slab = [], walls = [];
    for (const [name, face] of geometry.triangles) {
      const [p, q, r] = face;
      const positive = (q[0] - p[0]) * (r[1] - p[1]) > (q[1] - p[1]) * (r[0] - p[0]);
      if ((name === level.mesh_object || name.toLowerCase().includes("back stairs")) &&
          positive && face.every(point => Math.abs(point[2] - z) <= .025)) slab.push(face);
    }
    // The first riser from upstairs can intersect this floor's wall slice.
    const incoming = treads.filter(tread => tread.elevation_m > z && tread.elevation_m < z + .3);
    for (const [, face] of geometry.triangles) {
      const line = crossSection(face, z + .12);
      if (line && !isIncomingRiser(face, line, incoming)) walls.push(line);
    }
    return {slab, walls};
  });
  // The flight of the stair below that reaches down to the floor underneath, seen through the stair opening: drawn
  // first, so this floor's slab hides it except where the opening is (the front stairs on floor 2 show it).
  const deep = (geometry?.treads || []).filter(item => item.between_floors[1] === floor && item.tread_candidates.length)
    .flatMap(connection => floorTreads(connection, connection.between_floors[0]));
  context.fillStyle = "#252528";
  for (const tread of deep) {
    drawShape(context, treadSurface(tread).map(at), true);
    context.fill();
  }
  context.strokeStyle = "#7a7a80";
  context.lineWidth = 1;
  context.setLineDash([3, 3]);
  context.beginPath();
  for (const tread of deep) {
    const [x, y] = tread.center_xy_m;
    const half = tread.mesh_width_m / 2;
    addShape(context, (tread.run_axis === 0 ? [[x, y - half], [x, y + half]] : [[x - half, y], [x + half, y]]).map(at), false);
  }
  context.stroke();
  context.setLineDash([]);
  context.fillStyle = "#2f2f32";
  context.beginPath();
  for (const face of plan.slab) addShape(context, face.map(at), true);
  context.fill();

  // Fill everything people can stand on in the simulation, so no walked part is left black.
  context.fillStyle = "#2b2b2e";
  context.beginPath();
  for (const polygon of walkAreas.floors[floor] ?? []) for (const ring of polygon) addShape(context, ring.map(at), true);
  context.fill("evenodd");
  context.beginPath();
  for (const area of walkAreas.stairs) {
    if (area.upper !== floor && area.lower !== floor) continue;
    for (const polygon of area.plan) for (const ring of polygon) addShape(context, ring.map(at), true);
  }
  context.fill("evenodd");

  // Paint measured surfaces under the tread lines. The surrounding openings
  // keep the background colour wherever the model has no slab.
  for (const descending of [true, false]) {
    context.fillStyle = descending ? "#29292c" : "#333336";
    for (const landing of landings) {
      if ((landing[0][2] < z) !== descending) continue;
      drawShape(context, landing.map(at), true);
      context.fill();
    }
    context.fillStyle = descending ? "#28282b" : "#303033";
    const flight = treads.filter(tread => (tread.elevation_m < z - .025) === descending);
    for (const tread of flight) {
      drawShape(context, treadSurface(tread).map(at), true);
      context.fill();
    }
    context.strokeStyle = descending ? "#6a6a6f" : "#85858a";
    context.lineWidth = 1;
    context.setLineDash(descending ? [4, 3] : []);
    context.beginPath();
    for (const tread of flight) {
      const [x, y] = tread.center_xy_m;
      const half = tread.mesh_width_m / 2;
      const points = tread.run_axis === 0 ? [[x, y - half], [x, y + half]]
        : [[x - half, y], [x + half, y]];
      addShape(context, points.map(at), false);
    }
    context.stroke();
  }
  context.setLineDash([]);
  context.strokeStyle = "#9c9ca1";
  context.lineWidth = 1;
  context.beginPath();
  for (const line of plan.walls) addShape(context, line.map(at), false);
  context.stroke();
}

function drawExits(context) {
  for (const exit of geometry.exits) {
    const endpoints = exit.endpoints_xy_m.map(point => transform([...point, 1], 1));
    drawShape(context, endpoints);
    context.lineWidth = 2.4;
    context.strokeStyle = "#a9b8b0";
    context.stroke();
    context.fillStyle = "#cdd6d0";
    context.font = "12px Segoe UI";
    context.textAlign = "center";
    context.fillText("Exit " + exit.exit, (endpoints[0][0] + endpoints[1][0]) / 2,
                     (endpoints[0][1] + endpoints[1][1]) / 2 - 7);
    context.textAlign = "start";
  }
}

// Draw the building for `shown` (a floor, or 0 for all floors in 3D) into one picture per floor, and set up
// `transform` and `depthOf`, which place a point of a given floor on the screen.
function renderBuilding(shown, width, height) {
  const ratio = pixelRatio();
  const floors = shown === 0 ? geometry.floors.map(item => item.floor).sort((a, b) => a - b) : [shown];
  state.rendered = {zoom: state.zoom, pan: [...state.pan], floors, at: performance.now()};
  const bounds = geometry.bounds;
  const level = geometry.floors.find(item => item.floor === shown);
  const centre = bounds[0].map((value, i) => (value + bounds[1][i]) / 2);
  if (level) centre[2] = level.candidate_slab_top_z_m;
  const cos = Math.cos(state.yaw), sin = Math.sin(state.yaw);
  const tilt = Math.sin(state.tilt), rise = Math.cos(state.tilt);
  camera = {centre, cos, sin, tilt, rise};
  const raw = state.mode === "2d"
    ? ([x, y]) => [x - centre[0], -(y - centre[1]), 0]
    : ([x, y, z]) => {
        const dx = x - centre[0], dy = y - centre[1], dz = z - centre[2];
        // Same handedness as the 2D map: +x to the right and +y away from the viewer, so north stays at the
        // top when switching from 2D to 3D. (Nearer to the viewer = larger depth.)
        const away = sin * dx + cos * dy;
        return [cos * dx - sin * dy, -away * tilt - dz * rise, -away * rise + dz * tilt];
      };
  const spanX = bounds[1][0] - bounds[0][0], spanY = bounds[1][1] - bounds[0][1];
  const spanZ = bounds[1][2] - bounds[0][2];
  // Use the last fit angle for the camera scale so orbiting cannot change the zoom.
  const fitCos = Math.abs(Math.cos(state.fitYaw)), fitSin = Math.abs(Math.sin(state.fitYaw));
  const fitWidth = state.mode === "2d" ? spanX : fitCos * spanX + fitSin * spanY;
  const fitHeight = state.mode === "2d" ? spanY
    : (fitSin * spanX + fitCos * spanY) * Math.sin(state.fitTilt) + spanZ * Math.cos(state.fitTilt);
  fitScale = Math.min(width * .94 / fitWidth, height * .78 / fitHeight);
  depthOf = point => raw(point)[2];
  transform = point => {
    const [x, y] = raw(point);
    const scale = fitScale * state.zoom;
    return [width / 2 + x * scale + state.pan[0], height / 2 + y * scale + state.pan[1]];
  };
  for (const floor of floors) {
    const {surface, context} = layer(floor);
    surface.width = Math.round(width * ratio);
    surface.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    if (state.mode === "2d") drawPlan(context, floor);
    else {
      const faces = floorFaces(floor);
      if (!drawDepthFaces(faces, floor, width, height, Math.hypot(spanX, spanY, spanZ), context)) {
        const sorted = faces.map(item => ({...item,
          depth: item.face.reduce((sum, point) => sum + depthOf(point, floor), 0) / item.face.length}));
        for (const {face, fill} of sorted.sort((m, n) => m.depth - n.depth)) {
          drawShape(context, face.map(point => transform(point, floor)), true);
          context.fillStyle = fill;
          context.fill();
        }
      }
    }
    if (floor === 1) drawExits(context);
  }
}

let drawQueued = false, lastTouched = 0;

// Draw at most once per screen refresh, however many pointer events arrive.
function requestDraw() {
  if (drawQueued) return;
  drawQueued = true;
  requestAnimationFrame(() => { drawQueued = false; draw(); });
}

let settleTimer;
function touched() {
  lastTouched = performance.now();
  clearTimeout(settleTimer);              // once the view rests, draw the building sharp at its new size
  settleTimer = setTimeout(() => { state.dirty = true; requestDraw(); }, 160);
}

function draw() {
  if (!geometry) return;
  const ratio = pixelRatio();
  const width = Math.max(1, canvas.clientWidth), height = Math.max(1, canvas.clientHeight);
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    state.dirty = true;
  }
  const shown = state.floor;            // a floor, or 0 for all floors (3D only)
  const last = state.rendered;
  const moved = last && (state.zoom !== last.zoom || state.pan[0] !== last.pan[0] || state.pan[1] !== last.pan[1]);
  if (state.dirty || !last || shown !== state.drawnFloor || (moved && performance.now() - last.at > REDRAW_WHILE_MOVING_MS)) {
    if (state.pendingFocus) {                  // centre the view on a requested spot
      const {x, y, zoom} = state.pendingFocus;
      state.pendingFocus = null;
      state.zoom = zoom;
      state.pan = [0, 0];
      renderBuilding(shown, width, height);
      const z = geometry.floors.find(item => item.floor === shown)?.candidate_slab_top_z_m ?? 0;
      const [px, py] = transform([x, y, z]);
      state.pan = [width / 2 - px, height / 2 - py];
    }
    renderBuilding(shown, width, height);
    state.drawnFloor = shown;
    state.dirty = false;
  }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.fillStyle = "#161617";
  ctx.fillRect(0, 0, width, height);
  // The pictures were drawn at the zoom and pan of state.rendered: move and stretch them to the current view.
  const k = state.zoom / state.rendered.zoom;
  const dx = width / 2 + state.pan[0] - k * (width / 2 + state.rendered.pan[0]);
  const dy = height / 2 + state.pan[1] - k * (height / 2 + state.rendered.pan[1]);
  const blit = floor => ctx.drawImage(layer(floor).surface, dx, dy, width * k, height * k);
  get("play").textContent = state.playing ? "Pause" : "Play";
  get("time").textContent = seconds(state.clock);
  $timeline.value = state.clock;
  if (!run) {
    state.rendered.floors.forEach(blit);
    for (const id of ["current-floor", "movement", "arrival"]) get(id).textContent = "—";
    return;
  }
  drawGroup(shown, width, height, blit);
}

// Fire closures: the ground each floor has closed at this moment, from the run's `closures` log.
function drawClosures(shown, width, height) {
  const log = run.closures || [];
  let now = null;
  for (const entry of log) if (entry.time_s <= state.clock) now = entry; else break;
  if (!now) return;
  const floors = shown ? [shown] : Object.keys(now.floors || {}).map(Number);
  let closedGround = false;
  for (const floor of floors) {
    const shape = now.floors?.[floor];
    if (!shape) continue;
    closedGround = true;
    const z = floorHeight(floor) ?? 0;
    ctx.beginPath();
    const polygons = shape.type === "Polygon" ? [shape.coordinates] : shape.coordinates;
    for (const polygon of polygons) for (const ring of polygon) addShape(ctx, ring.map(([x, y]) => transform([x, y, z], floor)), true);
    ctx.fillStyle = "#d95a4a55";
    ctx.fill("evenodd");
    ctx.strokeStyle = "#d95a4a";
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }
  const closedStairs = (now.stairs || []).length, closedExits = (now.exits || []).length;
  if (closedGround || closedStairs || closedExits) {
    ctx.font = "12px Segoe UI";
    ctx.fillStyle = "#e7b0a8";
    const parts = [];
    if (closedGround) parts.push(shown ? "closed ground on this floor" : "closed ground");
    if (closedStairs) parts.push(closedStairs + " stair piece" + (closedStairs > 1 ? "s" : "") + " closed");
    if (closedExits) parts.push("Exit " + now.exits.join(", ") + " closed");
    ctx.fillText(parts.join(" · ") + "  (safety limits provisional)", 14, height - 44);
  }
}

// Guidance signs: where each sign points at this moment, from the run's `signs` log (only changes are saved).
function signsAt(time) {
  const now = {};
  for (const entry of run.signs.changes) {
    if (entry.time_s > time) break;
    Object.assign(now, entry.set);
  }
  return now;
}

const ADVISOR_NAMES = {dijkstra: "quickest-route guidance", dqn: "AI guidance (DQN)"};

function drawSigns(shown, width, height) {
  if (!run.signs || !state.signs) return;
  const now = signsAt(state.clock);
  const length = Math.max(11, Math.min(26, 6 + 3 * state.zoom));
  for (const [index, value] of Object.entries(now)) {
    const sign = run.signs.points[index];
    if (shown && shown !== sign.floor) continue;
    const z = floorHeight(sign.floor) ?? 0;
    const [x, y] = transform([...sign.xy_m, z], sign.floor);
    if (x < -30 || x > width + 30 || y < -30 || y > height + 30) continue;
    ctx.strokeStyle = ctx.fillStyle = value ? "#6fb7ff" : "#e0675a";
    ctx.lineWidth = 2;
    ctx.beginPath();
    if (!value) {                              // every way out is closed from here: a cross
      ctx.moveTo(x - 4, y - 4); ctx.lineTo(x + 4, y + 4);
      ctx.moveTo(x + 4, y - 4); ctx.lineTo(x - 4, y + 4);
      ctx.stroke();
      continue;
    }
    const [ax, ay] = transform([sign.xy_m[0] + value.along[0], sign.xy_m[1] + value.along[1], z], sign.floor);
    const size = Math.hypot(ax - x, ay - y) || 1;
    const ux = (ax - x) / size, uy = (ay - y) / size;
    const tipX = x + ux * length, tipY = y + uy * length;
    ctx.moveTo(x, y);
    ctx.lineTo(tipX - ux * 5, tipY - uy * 5);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(tipX, tipY);
    ctx.lineTo(tipX - ux * 7 - uy * 4.5, tipY - uy * 7 + ux * 4.5);
    ctx.lineTo(tipX - ux * 7 + uy * 4.5, tipY - uy * 7 - ux * 4.5);
    ctx.closePath();
    ctx.fill();
    if (state.zoom >= 5) {                     // zoomed in: say what the arrow leads to
      ctx.font = "11px Segoe UI";
      ctx.textAlign = "center";
      ctx.fillText(value.to.replace(/ \d-\d$/, "").replaceAll("-", " ").replace("exit", "Exit"), x, uy > 0 ? y - 7 : y + 14);   // on the side the arrow does not cover
      ctx.textAlign = "start";
    }
  }
  const advisor = ADVISOR_NAMES[run.signs.advisor] ?? run.signs.advisor;
  ctx.font = "12px Segoe UI";
  ctx.fillStyle = "#9ccdfb";
  ctx.fillText(run.signs.dynamic ? "Arrows: where the signs point (" + advisor + ")"
    : "Arrows: backup signs (" + advisor + "), only for people whose route is closed", 14, height - 62);
}

function drawGroup(shown, width, height, blit) {
  let waiting = 0, moving = 0, arrived = 0;
  const onFloor = new Map(), inside = {};
  for (const walker of run.walkers) {
    const samples = walker.positions;
    if (walker.arrival_time_s != null && state.clock >= walker.arrival_time_s) {
      arrived++;
      continue;
    }
    if (!samples.length || state.clock < samples[0].time_s) continue;
    let lo = 0, hi = samples.length;
    while (hi - lo > 1) {
      const mid = (hi + lo) >> 1;
      if (samples[mid].time_s <= state.clock) lo = mid;
      else hi = mid;
    }
    const a = samples[lo], b = samples[Math.min(hi, samples.length - 1)];
    const ratio = Math.max(0, Math.min(1, (state.clock - a.time_s) / (b.time_s - a.time_s || 1)));
    const position = a.xyz_m.map((value, i) => value + ratio * (b.xyz_m[i] - value));
    const floor = crowdDisplayFloor(walker, a.floor, position[2], position[0], position[1]);
    inside[floor] = (inside[floor] || 0) + 1;
    if (shown && shown !== floor) continue;
    const foot = transform(position, floor);
    if (foot[0] < -10 || foot[0] > width + 10 || foot[1] < -10 || foot[1] > height + 10) continue;

    if (a.waiting) waiting++;
    else moving++;
    const rise = position[2] - (floorHeight(floor) ?? position[2]);     // metres above (+) or below (-) the floor
    if (!onFloor.has(floor)) onFloor.set(floor, []);
    onFloor.get(floor).push({foot, waiting: a.waiting, direction: transform(b.xyz_m, floor), position, floor, rise,
                             onStair: Math.abs(rise) > .08, body: (walker.body_width_m || .45) / 2});
  }
  // Bodies are drawn at their real size when zoomed in, and never smaller than a dot you can see.
  const [ox, oy] = transform([0, 0, 0], shown || 1), [ex, ey] = transform([.5, 0, 0], shown || 1);
  const metre = Math.hypot(ex - ox, ey - oy) * 2;
  for (const floor of state.rendered.floors) {     // lower floors first, so a floor above covers them in 3D
    blit(floor);
    drawPeople(onFloor.get(floor) || [], metre);
  }
  drawClosures(shown, width, height);
  drawSigns(shown, width, height);
  showFloorCounts(inside);
  get("current-floor").textContent = shown ? "Floor " + shown : "All floors";
  get("movement-label").textContent = "Movement in view";
  get("movement").textContent = moving.toLocaleString("en-US") + " moving · " + waiting.toLocaleString("en-US") + " waiting";
  get("arrival").textContent = arrived.toLocaleString("en-US") + " of " + run.walkers.length.toLocaleString("en-US");
  get("arrival-bar").style.width = (100 * arrived / run.walkers.length) + "%";
  if (recorder?.state === "recording") {
    ctx.fillStyle = "#e4e4e6";
    ctx.font = "14px Segoe UI";
    ctx.fillText(run.title + "  ·  " + seconds(state.clock) + "  ·  " + arrived.toLocaleString("en-US") + " out", 14, height - 17);
  }
  updateStats();
}

// In 2D a stair shows two flights in the same place: the one coming down from the floor above and the one going
// down to the floor below. People are drawn by their height, like the stair lines (solid above, dashed below):
// above the floor bright and a little larger, below it dim and smaller, and the lower ones first, underneath.
function drawPeople(people, metre) {
  const is3d = state.mode === "3d";
  if (is3d) people.sort((a, b) => depthOf(a.position, a.floor) - depthOf(b.position, b.floor));
  else people.sort((a, b) => a.rise - b.rise);
  for (const person of people) {
    const [x, y] = person.foot;
    const below = !is3d && person.rise < -.08;
    const depthScale = is3d ? 1 : Math.max(.72, Math.min(1.22, 1 + person.rise * .11));
    const radius = Math.max(2.4, Math.min(12, person.body * metre)) * depthScale;
    const color = person.waiting ? "#e0a860" : "#d8d8dc";
    ctx.globalAlpha = below ? .45 : 1;
    if (is3d) {
      const height = Math.max(5, Math.min(26, 1.45 * fitScale * state.zoom * camera.rise));    // 1.45 m, never stretched
      ctx.beginPath();
      ctx.ellipse(x, y, radius + 1, radius * .55, 0, 0, Math.PI * 2);
      ctx.fillStyle = "#111112c0";
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(x, y - radius);
      ctx.lineTo(x, y - height);
      ctx.strokeStyle = "#19191a";
      ctx.lineCap = "round";
      ctx.lineWidth = radius * 2 + 2;
      ctx.stroke();
      ctx.strokeStyle = color;
      ctx.lineWidth = radius * 2;
      ctx.stroke();
      ctx.lineCap = "butt";
    } else {                             // a solid dot (on a stair: larger above the floor, faded below it)
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.strokeStyle = "#141415";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    if (!is3d && radius >= 6 && !person.waiting) {   // a short tick shows which way they are heading
      const dx = person.direction[0] - x, dy = person.direction[1] - y, length = Math.hypot(dx, dy);
      if (length > .5) {
        ctx.beginPath();
        ctx.moveTo(x + dx / length * radius * .3, y + dy / length * radius * .3);
        ctx.lineTo(x + dx / length * radius * .95, y + dy / length * radius * .95);
        ctx.strokeStyle = "#2a2a2d";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }
  }
  ctx.globalAlpha = 1;
}

// The floor buttons show how many people are on each floor right now.
let floorCountText = "";
function showFloorCounts(inside) {
  const text = JSON.stringify(inside);
  if (text === floorCountText) return;
  floorCountText = text;
  const all = Object.values(inside).reduce((sum, count) => sum + count, 0);
  for (const button of get("floors").children) {
    const floor = Number(button.dataset.floor);
    const count = floor ? inside[floor] || 0 : all;
    button.dataset.count = run?.walkers ? count.toLocaleString("en-US") : "";
    button.title = (floor ? "Floor " + floor : "All floors") +
      (run?.walkers ? " · " + count.toLocaleString("en-US") + " people inside now" : "");
  }
}

function crowdKey() {
  if (!run?.walkers) return;
  get("map-key").innerHTML = '<span><i class="dot"></i>Moving</span><span><i class="dot amber"></i>Waiting</span>' +
    (state.mode === "2d"
      ? '<span><i class="dot big"></i>Larger: on the stair from the floor above</span><span><i class="dot small"></i>Faded: on the stair going down</span>'
      : "");
}

// ----- the evacuation curve and the exit and stair counts under the map
let stats = null;
const curve = get("curve"), curveContext = curve.getContext("2d");

function upTo(times, time) {                     // how many sorted times are at or before `time`
  let lo = 0, hi = times.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function stairName(id) {          // rear-negative-x is "Rear −x"
  const name = String(id).replace("negative-x", "−x").replace("positive-x", "+x").replaceAll("-", " ");
  return name[0].toUpperCase() + name.slice(1);
}

function prepareStats() {
  get("insights").hidden = !run?.walkers;
  floorCountText = "";
  if (!run?.walkers) {
    stats = null;
    showFloorCounts({});
    return;
  }
  const total = run.walkers.length, exits = new Map(), stairs = new Map(), started = new Set();
  const add = (map, key, time) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(time);
  };
  for (const walker of run.walkers) if (walker.arrival_time_s != null) add(exits, walker.exit, walker.arrival_time_s);
  for (const event of run.events || []) {        // the stair each person first went down
    if (event.event !== "stair_entry" || started.has(event.walker)) continue;
    started.add(event.walker);
    add(stairs, event.staircase, event.time_s);
  }
  const rows = (map, name, list) => [...map].sort(([a], [b]) => String(a).localeCompare(String(b), "en", {numeric: true}))
    .map(([key, times]) => {
      times.sort((a, b) => a - b);
      const item = document.createElement("li");
      item.innerHTML = '<span class="name"></span><span class="bar"><i class="final"></i><i class="now"></i></span><span class="count"></span>';
      item.querySelector(".name").textContent = name(key);
      item.querySelector(".final").style.width = (100 * times.length / total) + "%";
      item.title = (typeof key === "string" ? key.replaceAll("-", " ") : name(key)) + ": " + times.length.toLocaleString("en-US") + " people in the whole run (" +
        Math.round(100 * times.length / total) + "%)";
      list.append(item);
      return {times, now: item.querySelector(".now"), count: item.querySelector(".count"), shown: -1};
    });
  get("exit-counts").replaceChildren();
  get("stair-counts").replaceChildren();
  stats = {
    total,
    arrivals: run.walkers.map(walker => walker.arrival_time_s).filter(time => time != null).sort((a, b) => a - b),
    rows: [...rows(exits, key => "Exit " + key, get("exit-counts")),
           ...rows(stairs, stairName, get("stair-counts"))],
    picture: null, pictureKey: "",
  };
}

function updateStats() {
  if (!stats) return;
  for (const row of stats.rows) {
    const count = upTo(row.times, state.clock);
    if (count === row.shown) continue;
    row.shown = count;
    row.now.style.width = (100 * count / stats.total) + "%";
    row.count.textContent = count.toLocaleString("en-US") + " / " + row.times.length.toLocaleString("en-US");
  }
  drawCurve();
}

const CURVE_PAD = {left: 10, right: 10, top: 12, bottom: 20};
function curveX(time, width) {
  const duration = run.duration_s ?? run.arrival_time_s ?? 1;
  return CURVE_PAD.left + (width - CURVE_PAD.left - CURVE_PAD.right) * time / duration;
}
function curveY(count, height) {
  return height - CURVE_PAD.bottom - (height - CURVE_PAD.top - CURVE_PAD.bottom) * count / stats.total;
}

function drawCurve() {
  if (!stats || get("insights").hidden) return;
  const ratio = pixelRatio(), width = Math.max(1, curve.clientWidth), height = Math.max(1, curve.clientHeight);
  if (curve.width !== Math.round(width * ratio) || curve.height !== Math.round(height * ratio)) {
    curve.width = Math.round(width * ratio);
    curve.height = Math.round(height * ratio);
  }
  const key = [run.id, width, height, ratio].join("|");
  if (stats.pictureKey !== key) {                // the curve itself is drawn once; only the marker moves
    stats.pictureKey = key;
    const picture = stats.picture ??= document.createElement("canvas");
    picture.width = curve.width;
    picture.height = curve.height;
    const context = picture.getContext("2d");
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    context.strokeStyle = "#2e2f34";
    context.lineWidth = 1;
    context.font = "11px Segoe UI";
    context.fillStyle = "#7d7e85";
    for (const share of [.25, .5, .75, 1]) {
      const y = Math.round(curveY(stats.total * share, height)) + .5;
      context.beginPath();
      context.moveTo(CURVE_PAD.left, y);
      context.lineTo(width - CURVE_PAD.right, y);
      context.stroke();
      context.fillText(Math.round(share * 100) + "%", CURVE_PAD.left + 2, y - 3);
    }
    const duration = run.duration_s ?? run.arrival_time_s ?? 1;
    context.beginPath();
    context.moveTo(curveX(0, width), curveY(0, height));
    stats.arrivals.forEach((time, index) => {
      context.lineTo(curveX(time, width), curveY(index, height));
      context.lineTo(curveX(time, width), curveY(index + 1, height));
    });
    context.lineTo(curveX(duration, width), curveY(stats.arrivals.length, height));
    context.strokeStyle = "#d8d8dc";
    context.lineWidth = 1.6;
    context.stroke();
    context.lineTo(curveX(duration, width), curveY(0, height));
    context.lineTo(curveX(0, width), curveY(0, height));
    context.fillStyle = "#d8d8dc12";
    context.fill();
    context.fillStyle = "#7d7e85";
    context.fillText("0:00", CURVE_PAD.left, height - 5);
    context.textAlign = "right";
    context.fillText(seconds(duration), width - CURVE_PAD.right, height - 5);
    context.textAlign = "start";
  }
  curveContext.setTransform(ratio, 0, 0, ratio, 0, 0);
  curveContext.clearRect(0, 0, width, height);
  curveContext.drawImage(stats.picture, 0, 0, width, height);
  const out = upTo(stats.arrivals, state.clock), x = curveX(state.clock, width), y = curveY(out, height);
  curveContext.strokeStyle = "#d9a566";
  curveContext.lineWidth = 1;
  curveContext.beginPath();
  curveContext.moveTo(Math.round(x) + .5, CURVE_PAD.top - 4);
  curveContext.lineTo(Math.round(x) + .5, height - CURVE_PAD.bottom);
  curveContext.stroke();
  curveContext.beginPath();
  curveContext.arc(x, y, 3.5, 0, Math.PI * 2);
  curveContext.fillStyle = "#d9a566";
  curveContext.fill();
  get("curve-now").textContent = out.toLocaleString("en-US") + " of " + stats.total.toLocaleString("en-US") +
    " out (" + Math.round(100 * out / stats.total) + "%) at " + seconds(state.clock);
}

// Click or drag on the curve to jump to that moment.
curve.addEventListener("pointerdown", event => {
  if (!stats) return;
  curve.setPointerCapture(event.pointerId);
  const seek = move => {
    const rect = curve.getBoundingClientRect(), duration = run.duration_s ?? run.arrival_time_s ?? 0;
    const share = (move.clientX - rect.left - CURVE_PAD.left) / (rect.width - CURVE_PAD.left - CURVE_PAD.right);
    state.clock = Math.max(0, Math.min(duration, share * duration));
    state.playing = false;
    requestDraw();
  };
  seek(event);
  curve.onpointermove = move => { if (curve.hasPointerCapture(event.pointerId)) seek(move); };
});
new ResizeObserver(() => drawCurve()).observe(curve);

get("signs").addEventListener("click", () => {
  state.signs = !state.signs;
  get("signs").setAttribute("aria-pressed", String(state.signs));
  draw();
});
get("play").addEventListener("click", () => {
  if (!run) return;
  if (state.clock >= (run.duration_s ?? run.arrival_time_s)) state.clock = 0;
  state.playing = !state.playing;
  draw();
});
$timeline.addEventListener("input", () => {
  state.clock = Number($timeline.value);
  state.playing = false;
  draw();
});
// ----- moving around the view
const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

function limitPan() {
  const reach = [canvas.clientWidth, canvas.clientHeight].map(size => size * (.5 + .45 * state.zoom));
  state.pan = state.pan.map((value, axis) => clamp(value, -reach[axis], reach[axis]));
}

// Zoom keeping the point under (x, y), in pixels from the canvas centre, where it is.
function zoomAt(factor, x = 0, y = 0) {
  const next = clamp(state.zoom * factor, MIN_ZOOM, MAX_ZOOM), k = next / state.zoom;
  state.pan = [x - (x - state.pan[0]) * k, y - (y - state.pan[1]) * k];
  state.zoom = next;
  limitPan();
  touched();
  requestDraw();
}

function panBy(dx, dy) {
  state.pan = [state.pan[0] + dx, state.pan[1] + dy];
  limitPan();
  touched();
  requestDraw();
}

function orbitBy(dx, dy) {
  state.yaw += dx * .008;
  state.tilt = clamp(state.tilt + dy * .006, .15, 1.4);
  state.dirty = true;
  touched();
  requestDraw();
}

function fitView() {
  state.zoom = 1;
  state.pan = [0, 0];
  state.vx = state.vy = 0;
  state.fitYaw = state.yaw;
  state.fitTilt = state.tilt;
  state.dirty = true;
  draw();
}

get("fit").addEventListener("click", fitView);
get("zoom-in").addEventListener("click", () => zoomAt(1.4));
get("zoom-out").addEventListener("click", () => zoomAt(1 / 1.4));

function setRotateTool(on) {
  state.rotateTool = on;
  get("tool-move").setAttribute("aria-pressed", String(!on));
  get("tool-rotate").setAttribute("aria-pressed", String(on));
  canvas.classList.toggle("rotating", on && state.mode === "3d");
}
get("tool-move").addEventListener("click", () => setRotateTool(false));
get("tool-rotate").addEventListener("click", () => setRotateTool(true));

function setView(mode) {
  state.mode = mode;
  if (mode === "3d") {
    state.tilt = state.fitTilt = state.floor === 0 ? ALL_FLOORS_TILT : ONE_FLOOR_TILT;
    state.fitYaw = state.yaw;
  }
  get("two-d").setAttribute("aria-pressed", String(mode === "2d"));
  get("three-d").setAttribute("aria-pressed", String(mode === "3d"));
  get("drag-tool").hidden = mode === "2d";
  get("floors").querySelector('[data-floor="0"]').hidden = mode === "2d";
  if (mode === "2d" && state.floor === 0) setFloor(2);
  setRotateTool(state.rotateTool);
  get("view-hint").textContent = (mode === "3d" ? "Drag to move · Right-drag to rotate" : "Drag to move") +
    " · Scroll to zoom · Space play/pause · W/S fly toward the pointer · A/D sideways · Q/E down/up · F fit";
  crowdKey();
  state.dirty = true;
  draw();
}

for (const [id, mode] of [["two-d", "2d"], ["three-d", "3d"]]) {
  get(id).addEventListener("click", () => setView(mode));
}

// Keys held down move the view smoothly; they are applied once per frame in tick().
const held = new Set();
const keyNames = {arrowup: "up", arrowdown: "down", arrowleft: "left", arrowright: "right",
  w: "forward", s: "back", a: "left", d: "right", e: "up", q: "down", "+": "forward", "=": "forward", "-": "back", "_": "back"};
let lookAt = [0, 0];     // where the mouse is over the map: W flies toward it, like steering in a game
canvas.addEventListener("pointermove", event => {
  lookAt = centreOf(canvas.getBoundingClientRect(), event.clientX, event.clientY);
});
canvas.addEventListener("keydown", event => {
  if (event.ctrlKey || event.altKey || event.metaKey) return;
  const key = event.key.toLowerCase();
  if (key === "f" || key === "0") { event.preventDefault(); fitView(); return; }
  if (!Object.hasOwn(keyNames, key)) return;
  event.preventDefault();
  held.add(keyNames[key]);
  if (event.shiftKey) held.add("fast");
});
canvas.addEventListener("keyup", event => {
  const name = keyNames[event.key.toLowerCase()];
  if (name) held.delete(name);
  if (!event.shiftKey) held.delete("fast");
});
canvas.addEventListener("blur", () => held.clear());

function applyKeys(seconds) {
  if (!held.size) return;
  const step = 520 * seconds * (held.has("fast") ? 2.5 : 1);
  const dx = (held.has("left") ? 1 : 0) - (held.has("right") ? 1 : 0);
  const dy = (held.has("up") ? 1 : 0) - (held.has("down") ? 1 : 0);
  if (dx || dy) panBy(dx * step, dy * step);
  const fly = (held.has("forward") ? 1 : 0) - (held.has("back") ? 1 : 0);
  if (fly) zoomAt(Math.exp(fly * 1.6 * seconds * (held.has("fast") ? 2.5 : 1)), lookAt[0], lookAt[1]);
}

// Pointers: one finger or the mouse moves (or rotates) the view, two fingers pinch and move it.
const pointers = new Map();
let gesture = null;

function centreOf(rect, x, y) {
  return [x - rect.left - rect.width / 2, y - rect.top - rect.height / 2];
}

canvas.addEventListener("pointerdown", event => {
  canvas.focus({preventScroll: true});
  canvas.setPointerCapture(event.pointerId);
  pointers.set(event.pointerId, {x: event.clientX, y: event.clientY});
  state.vx = state.vy = 0;
  const rotate = state.mode === "3d" && (event.button === 2 || event.ctrlKey || event.altKey ||
    (state.rotateTool && event.button === 0 && !event.shiftKey));
  gesture = {rotate};
  canvas.classList.add("dragging");
});

canvas.addEventListener("pointermove", event => {
  const point = pointers.get(event.pointerId);
  if (!point) return;
  const before = [...pointers.values()].map(item => ({...item}));
  point.x = event.clientX;
  point.y = event.clientY;
  if (pointers.size >= 2) {
    const [a, b] = [...pointers.values()], [p, q] = before;
    const now = Math.hypot(a.x - b.x, a.y - b.y), then = Math.hypot(p.x - q.x, p.y - q.y) || now;
    const [mx, my] = centreOf(canvas.getBoundingClientRect(), (a.x + b.x) / 2, (a.y + b.y) / 2);
    panBy((a.x + b.x) / 2 - (p.x + q.x) / 2, (a.y + b.y) / 2 - (p.y + q.y) / 2);
    zoomAt(now / then, mx, my);
    return;
  }
  const dx = event.clientX - before[0].x, dy = event.clientY - before[0].y;
  if (gesture?.rotate) orbitBy(dx, dy);
  else {
    panBy(dx, dy);
    state.vx = dx; state.vy = dy;       // remembered for the glide when the pointer is let go
    state.moveAt = performance.now();
  }
});

function release(event) {
  if (!pointers.delete(event.pointerId)) return;
  if (pointers.size) { state.vx = state.vy = 0; return; }
  canvas.classList.remove("dragging");
  if (performance.now() - state.moveAt > 80) state.vx = state.vy = 0;   // let go after resting: no glide
  gesture = null;
}
for (const name of ["pointerup", "pointercancel"]) canvas.addEventListener(name, release);
canvas.addEventListener("contextmenu", event => event.preventDefault());

canvas.addEventListener("wheel", event => {
  event.preventDefault();
  const lines = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 400 : 1;
  const [x, y] = centreOf(canvas.getBoundingClientRect(), event.clientX, event.clientY);
  zoomAt(Math.exp(-event.deltaY * lines * (event.ctrlKey ? .01 : .0016)), x, y);
}, {passive: false});

canvas.addEventListener("dblclick", event => {
  const [x, y] = centreOf(canvas.getBoundingClientRect(), event.clientX, event.clientY);
  zoomAt(event.shiftKey ? .5 : 2, x, y);
});

get("record").addEventListener("click", () => {
  if (recorder?.state === "recording") {
    recorder.stop();
    return;
  }
  if (!run || !window.MediaRecorder || !canvas.captureStream) {
    notice("Recording is unavailable in this browser.");
    return;
  }
  const stream = canvas.captureStream(30);
  try {
    const type = ["video/webm;codecs=vp8", "video/webm", "video/mp4"]
      .find(candidate => MediaRecorder.isTypeSupported(candidate));
    recorder = new MediaRecorder(stream, type ? {mimeType: type} : {});
  } catch {
    stream.getTracks().forEach(track => track.stop());
    notice("This browser could not start video recording.");
    return;
  }
  const chunks = [], name = run.id;
  recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
  recorder.onstop = () => {
    stream.getTracks().forEach(track => track.stop());
    get("record").textContent = "Record";
    if (!chunks.length) {
      notice("No video frames were captured. Play briefly before stopping the recording.");
      return;
    }
    if (recordedUrl) URL.revokeObjectURL(recordedUrl);
    const type = recorder.mimeType || "video/webm";
    recordedUrl = URL.createObjectURL(new Blob(chunks, {type}));
    const download = document.createElement("a");
    download.href = recordedUrl;
    download.download = name + (type.includes("mp4") ? ".mp4" : ".webm");
    download.click();
  };
  if (state.clock >= (run.duration_s ?? run.arrival_time_s)) state.clock = 0;
  recorder.start(250);
  state.playing = true;
  get("record").textContent = "Stop recording";
  draw();
});

// Space plays and pauses, unless a form control has the keyboard.
document.addEventListener("keydown", event => {
  if (event.key !== " " || event.ctrlKey || event.altKey || event.metaKey || event.repeat) return;
  if (event.target.closest?.("input, select, textarea, button, summary, a")) return;
  event.preventDefault();
  get("play").click();
});
new ResizeObserver(draw).observe(canvas);

let previousTime = performance.now();
function tick(now) {
  const frame = Math.min((now - previousTime) / 1000, .1);
  applyKeys(frame);
  if (!pointers.size && (state.vx || state.vy)) {       // glide after a drag, slowing to a stop
    panBy(state.vx, state.vy);
    const slow = Math.pow(.86, frame * 60);
    state.vx *= slow;
    state.vy *= slow;
    if (Math.hypot(state.vx, state.vy) < .3) state.vx = state.vy = 0;
  }
  if (state.playing && run) {
    const duration = run.duration_s ?? run.arrival_time_s;
    state.clock = Math.min(duration,
      state.clock + Math.min((now - previousTime) / 1000, .2) * Number(get("speed").value));
    state.playing = state.clock < duration;
    draw();
    if (!state.playing && recorder?.state === "recording") recorder.stop();
  }
  previousTime = now;
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

async function initialize() {
  [geometry, state.records, walkAreas] = await Promise.all([
    request("/api/geometry"), request("/api/runs"),
    request("/api/stair-areas").catch(() => walkAreas),
  ]);
  const floorButtons = [...geometry.floors.map(floor => [floor.floor, String(floor.floor), "Floor " + floor.floor]),
    [0, "All", "All floors"]].map(([number, label, title]) => {
    const button = document.createElement("button");
    button.textContent = label;
    button.title = title;
    button.dataset.floor = number;
    button.hidden = number === 0;
    button.addEventListener("click", () => setFloor(number));
    return button;
  });
  get("floors").replaceChildren(...floorButtons);
  setFloor(state.floor);
  setView(state.mode);
  const params = new URLSearchParams(location.search);
  const choice = params.get("run") || state.records[0]?.id;
  if (choice) await selectRun(choice);
  const initialFloor = params.get("floor");
  if (geometry.floors.some(floor => String(floor.floor) === initialFloor)) {
    setFloor(Number(initialFloor));
  }
  const stair = params.get("stair") && stairCentre(params.get("stair"), state.floor);
  if (stair) state.pendingFocus = {...stair, zoom: 4};
  else if (params.has("x") && params.has("y")) {
    const focus = [Number(params.get("x")), Number(params.get("y"))];
    if (focus.every(Number.isFinite)) state.pendingFocus = {x: focus[0], y: focus[1], zoom: 3};
  }
  state.dirty = true;
  const requestedTime = Number(params.get("t"));
  if (run && Number.isFinite(requestedTime) && requestedTime > 0) {
    state.clock = Math.min(requestedTime, run.duration_s ?? run.arrival_time_s);
  }
  if (params.get("mode") === "3d") setView("3d");
  else draw();
}
initialize().catch(error => notice(error.message));
