// Arcloop CAD front-end. Every action is a tool call through /api/tool or /api/agent (same registry the agent uses).
import * as THREE from "three";
import { OrbitControls } from "/static/vendor/OrbitControls.js";

const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const api = async (u, b) => { const r = await fetch(u, b ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(b)} : {});
  if (!r.ok) throw new Error(await r.text()); return r.json(); };
const toast = t => { const e = $("#toast"); e.textContent = t; e.style.display = "block"; clearTimeout(e._t); e._t = setTimeout(() => e.style.display = "none", 3200); };
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
let PREFS = JSON.parse(localStorage.getItem("arcloop.prefs") || "{}");
PREFS = {units: "mm", theme: "dark", tolerance: 0.08, snap: 1, material: "AISI_1045", ...PREFS};
const U = () => PREFS.units === "in" ? 25.4 : 1;
const fmtL = v => v == null ? "–" : (v / U()).toFixed(PREFS.units === "in" ? 4 : 3).replace(/\.?0+$/, "") + " " + PREFS.units;
const toMM = v => Number(v) * U();
document.body.classList.toggle("light", PREFS.theme === "light");

// =================================================================== viewport
const SK = {on: false, data: null, tool: "select", view: {cx: 0, cy: 0, s: 4}, sel: [], pending: [], drag: null, hover: null, mouse: null};
const view = $("#view"), renderer = new THREE.WebGLRenderer({antialias: true});
renderer.setPixelRatio(devicePixelRatio); renderer.localClippingEnabled = true; view.prepend(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 1e6); camera.up.set(0, 0, 1); camera.position.set(200, -260, 180);
const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true;
scene.add(new THREE.HemisphereLight(0xeef3ff, 0x3a4250, 2.2)); const dl = new THREE.DirectionalLight(0xffffff, 1.4); scene.add(dl); camera.add(dl); dl.position.set(0.5, 1, 1); scene.add(camera);
const grid = new THREE.GridHelper(400, 40, 0x334055, 0x222a36); grid.rotation.x = Math.PI / 2; scene.add(grid); scene.add(new THREE.AxesHelper(30));
const clip = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0); let clipOn = false;
let partGroup = new THREE.Group(); scene.add(partGroup);
let part = null, edgeLines = [], cloud = null, wire = false, showEdges = true, fieldIdx = -1, fields = [], lastBox = null, MESH = null;
let MODE = "part", STATE = null, SEL = [];  // SEL: [{kind:'face'|'edge', id}]
const BASE = new THREE.Color(0x9fb4cf), HIL = new THREE.Color(0xff8a3d), HOV = new THREE.Color(0xc4d6ee);
function setBg() { scene.background = new THREE.Color(getComputedStyle(document.body).getPropertyValue("--vp").trim() || "#12161d"); }
setBg();
function resize() { const w = view.clientWidth, h = view.clientHeight; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); if (SK.on) drawSketch(); }
new ResizeObserver(resize).observe(view); resize();
(function loop() { requestAnimationFrame(loop); controls.update(); renderer.render(scene, camera); })();

function clearPart() { partGroup.clear(); part = null; edgeLines = []; }
function buildPart(m) {
  clearPart(); MESH = m; if (!m) return;
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(m.vertices, 3)); g.setIndex(m.faces); g.computeVertexNormals();
  const n = m.vertices.length / 3, col = new Float32Array(n * 3); for (let i = 0; i < n; i++) BASE.toArray(col, i * 3);
  g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  part = new THREE.Mesh(g, new THREE.MeshStandardMaterial({vertexColors: true, metalness: .5, roughness: .4, wireframe: wire, side: THREE.DoubleSide,
    transparent: true, opacity: 1, clippingPlanes: clipOn ? [clip] : [], clipShadows: true}));
  partGroup.add(part);
  (m.edges || []).forEach((pts, i) => {
    const eg = new THREE.BufferGeometry().setFromPoints(pts.map(p => new THREE.Vector3(...p)));
    const l = new THREE.Line(eg, new THREE.LineBasicMaterial({color: 0x0b0e13, clippingPlanes: clipOn ? [clip] : []})); l.userData.edge = i; l.visible = showEdges;
    edgeLines.push(l); partGroup.add(l);
  });
  if (!m.edges) { const e = new THREE.LineSegments(new THREE.EdgesGeometry(g, 25), new THREE.LineBasicMaterial({color: 0x0b0e13})); edgeLines.push(e); partGroup.add(e); }
  g.computeBoundingBox(); const first = !lastBox; lastBox = g.boundingBox; if (first) fit("iso");
  paintSel();
}
let asmCount = 0;
function buildAssembly(a) {
  clearPart(); MESH = null; if (!a) return; const box = new THREE.Box3();
  if (a.components.length !== asmCount) { asmCount = a.components.length; lastBox = null; }
  a.components.forEach(c => {
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(c.vertices, 3)); g.setIndex(c.faces); g.computeVertexNormals();
    const hue = (parseInt(c.id.slice(1)) * 0.17) % 1;
    const mesh = new THREE.Mesh(g, new THREE.MeshStandardMaterial({color: new THREE.Color().setHSL(hue, .35, .62), metalness: .4, roughness: .45, side: THREE.DoubleSide}));
    const M = new THREE.Matrix4().fromArray(c.matrix); mesh.applyMatrix4(M); mesh.userData.comp = c.id;
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(g, 25), new THREE.LineBasicMaterial({color: 0x0b0e13})); e.applyMatrix4(M);
    partGroup.add(mesh, e); box.expandByObject(mesh);
  });
  const first = !lastBox; lastBox = box; if (first) fit("iso");
}
function paintSel() {
  if (!part || !MESH || !MESH.face_id) return;
  const col = part.geometry.getAttribute("color"), idx = part.geometry.index.array, fid = MESH.face_id;
  const selF = new Set(SEL.filter(s => s.kind === "face").map(s => s.id));
  for (let t = 0; t < fid.length; t++) { const c = selF.has(fid[t]) ? HIL : BASE; for (let k = 0; k < 3; k++) c.toArray(col.array, idx[t * 3 + k] * 3); }
  col.needsUpdate = true;
  const selE = new Set(SEL.filter(s => s.kind === "edge").map(s => s.id));
  edgeLines.forEach(l => { if (l.userData.edge != null) { l.material.color.set(selE.has(l.userData.edge) ? 0xff5d00 : 0x0b0e13); l.material.linewidth = 2; } });
  renderSelPanel();
}
function faceUV(f, p) {   // same frame as kernel occ_ops.face_frame
  if (!p) return [0, 0]; const n = new THREE.Vector3(...f.normal);
  const x = Math.abs(n.z) < 0.9 ? new THREE.Vector3(0, 0, 1).cross(n).normalize() : new THREE.Vector3(1, 0, 0);
  const y = n.clone().cross(x); const d = new THREE.Vector3(...p).sub(new THREE.Vector3(...f.center));
  return [d.dot(x), d.dot(y)];
}
function fit(dir = "iso") {
  if (!lastBox) return; const c = new THREE.Vector3(); lastBox.getCenter(c); const s = lastBox.getSize(new THREE.Vector3()).length() || 100;
  const d = {iso: [1, -1.3, .9], front: [0, -1, 0], top: [0, -0.0001, 1], right: [1, 0, 0]}[dir];
  camera.position.set(c.x + d[0] * s * .8, c.y + d[1] * s * .8, c.z + d[2] * s * .8); controls.target.copy(c); grid.position.set(c.x, c.y, lastBox.min.z - .01);
  if (!clipOn) secRange();
}
// --------------------------------------------------------------- picking
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2(); let downAt = null;
renderer.domElement.addEventListener("pointerdown", e => downAt = [e.clientX, e.clientY]);
renderer.domElement.addEventListener("pointerup", e => {
  if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 4 || e.button !== 0) return;
  const hit = pick(e); if (!e.shiftKey && !e.ctrlKey) SEL = [];
  if (hit) { const i = SEL.findIndex(s => s.kind === hit.kind && s.id === hit.id); i >= 0 ? SEL.splice(i, 1) : SEL.push({...hit, point: hit.point && hit.point.toArray()}); }
  paintSel();
});
renderer.domElement.addEventListener("pointermove", e => { const h = pick(e, true); $("#coords").textContent = h && h.point ? `x ${fmtL(h.point.x)}  y ${fmtL(h.point.y)}  z ${fmtL(h.point.z)}` : ""; });
function pick(e, hover) {
  if (MODE !== "part" || !part) return null;
  const r = renderer.domElement.getBoundingClientRect(); mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(mouse, camera); ray.params.Line.threshold = (lastBox ? lastBox.getSize(new THREE.Vector3()).length() : 100) / 250;
  const fh = ray.intersectObject(part)[0];
  const eh = showEdges ? ray.intersectObjects(edgeLines.filter(l => l.userData.edge != null))[0] : null;
  if (eh && (!fh || eh.distance <= fh.distance + ray.params.Line.threshold * 2)) return {kind: "edge", id: eh.object.userData.edge, point: eh.point};
  if (fh && MESH.face_id) return {kind: "face", id: MESH.face_id[fh.faceIndex], point: fh.point};
  return fh ? {kind: "body", id: 0, point: fh.point} : null;
}
function renderSelPanel() {
  const p = $("#selpanel"); if (!SEL.length || MODE !== "part") { p.hidden = true; return; } p.hidden = false;
  const faces = SEL.filter(s => s.kind === "face"), edges = SEL.filter(s => s.kind === "edge");
  const info = SEL.map(s => { if (s.kind === "face") { const f = MESH.face_refs[s.id]; return `face f${s.id} · ${f.type} · ${fmtL(Math.sqrt(f.area)) && (f.area / U() / U()).toFixed(2)} ${PREFS.units}²`; }
    const ed = MESH.edge_refs[s.id]; return `edge e${s.id} · ${ed.type} · ${fmtL(ed.length)}`; }).join("<br>");
  p.innerHTML = `<b>Selection</b> <span class="small">(shift+click to add)</span><div class="small" style="margin:4px 0">${info}</div><div class="row">` +
    (faces.length === 1 && MESH.face_refs[faces[0].id].type === "PLANE" ? `<button data-a="hole">Hole here</button><button data-a="sketch">Sketch on face</button>` : "") +
    (edges.length ? `<button data-a="fillet">Fillet</button><button data-a="chamfer">Chamfer</button>` : "") +
    (SEL.length <= 2 ? `<button data-a="measure">Measure</button>` : "") + `<button data-a="clear">Clear</button></div>`;
  p.querySelectorAll("[data-a]").forEach(b => b.onclick = () => selAction(b.dataset.a));
}
function selAction(a) {
  const faces = SEL.filter(s => s.kind === "face").map(s => s.id), edges = SEL.filter(s => s.kind === "edge").map(s => s.id);
  if (a === "clear") { SEL = []; paintSel(); }
  if (a === "hole") { const s = SEL.find(x => x.kind === "face"), f = MESH.face_refs[s.id], uv = faceUV(f, s.point);
    openForm(T("hole_on_face"), {face: faces[0], diameter: 8, depth: 10, u: +uv[0].toFixed(3), v: +uv[1].toFixed(3)}); }
  if (a === "sketch") runTool("sketch_new", {face: faces[0]});
  if (a === "fillet") openForm(T("fillet_selected"), {edges, radius: 2});
  if (a === "chamfer") openForm(T("chamfer_selected"), {edges, size: 1});
  if (a === "measure") { const refs = SEL.map(s => (s.kind === "face" ? "f" : "e") + s.id); runTool("measure", {a: refs[0], ...(refs[1] ? {b: refs[1]} : {})}); }
}
// --------------------------------------------------------------- view bar
$$("[data-v]").forEach(b => b.onclick = () => fit(b.dataset.v));
$("#bFit").onclick = () => fit("iso");
$("#bWire").onclick = () => { wire = !wire; if (part) part.material.wireframe = wire; $("#bWire").classList.toggle("on", wire); };
$("#bEdges").onclick = () => { showEdges = !showEdges; edgeLines.forEach(l => l.visible = showEdges); $("#bEdges").classList.toggle("on", !showEdges); };
function secRange() {
  if (!lastBox) return; const ax = {YZ: "x", XZ: "y", XY: "z"}[$("#secPlane").value], r = $("#secPos");
  r.min = (lastBox.min[ax] + 0.01).toFixed(2); r.max = (lastBox.max[ax] - 0.01).toFixed(2); r.value = ((lastBox.min[ax] + lastBox.max[ax]) / 2).toFixed(2);
}
$("#bSection").onclick = () => { clipOn = !clipOn; $("#secbar").hidden = !clipOn; $("#bSection").classList.toggle("on", clipOn); if (clipOn) secRange(); updClip(); if (STATE) render(STATE); };
function updClip() {
  const n = {YZ: [-1, 0, 0], XZ: [0, -1, 0], XY: [0, 0, -1]}[$("#secPlane").value], v = Number($("#secPos").value);
  clip.normal.set(...n); clip.constant = v; $("#secVal").textContent = fmtL(v);
  partGroup.traverse(o => { if (o.material) o.material.clippingPlanes = clipOn ? [clip] : []; });
}
$("#secPlane").onchange = () => { secRange(); updClip(); }; $("#secPos").oninput = updClip;
$("#secAdd").onclick = () => runTool("section_view", {plane: $("#secPlane").value, offset: Number($("#secPos").value),
  label: String.fromCharCode(65 + ($$("#drawing [data-view^=section]").length || (STATE?.drawing_svg?.match(/SECTION/g) || []).length))});
$("#bField").onclick = async () => {
  if (cloud) { scene.remove(cloud); cloud = null; }
  fieldIdx = fields.length ? (fieldIdx + 1) % (fields.length + 1) : -1;
  if (fieldIdx < 0 || fieldIdx === fields.length) { fieldIdx = -1; $("#bField").textContent = "Field: off"; $("#legend").textContent = ""; if (part) part.material.opacity = 1; return; }
  const name = fields[fieldIdx], f = await api("/api/field/" + name);
  let lo = Infinity, hi = -Infinity; f.vals.forEach(v => { lo = Math.min(lo, v); hi = Math.max(hi, v); });
  const pos = [], col = []; f.pts.forEach((p, i) => { pos.push(...p); const t = (f.vals[i] - lo) / ((hi - lo) || 1); const c = new THREE.Color().setHSL(.66 * (1 - t), 1, .5); col.push(c.r, c.g, c.b); });
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  cloud = new THREE.Points(g, new THREE.PointsMaterial({size: 2.2, vertexColors: true, sizeAttenuation: false})); scene.add(cloud); if (part) part.material.opacity = .18;
  $("#bField").textContent = "Field: " + name; $("#legend").innerHTML = `<b>${name}</b> &nbsp; <span style="color:#36f">${lo.toFixed(2)}</span> → <span style="color:#f33">${hi.toFixed(2)}</span>`;
};
$("#bMeasure").onclick = () => SEL.length ? selAction("measure") : toast("Select one or two faces/edges in the viewport, then Measure (M).");
$("#bSketch").onclick = () => { const f = SEL.find(s => s.kind === "face"); if (f) return runTool("sketch_new", {face: f.id});
  openForm(T("sketch_new"), {plane: "XY"}); };

// =================================================================== state
let TOOLS = []; const T = n => TOOLS.find(t => t.name === n);
function render(st) {
  if (!st) return; STATE = st;
  $("#kern").textContent = "kernel: " + st.kernel; $("#rt").textContent = "agent: " + st.runtime;
  if (MODE === "asm") buildAssembly(st.assembly); else buildPart(st.mesh);
  fields = st.fields || [];
  const d = st.document;
  $("#tree").innerHTML = d && d.features.length ? d.features.map(f => `<div class="feat ${f.suppressed ? "sup" : ""}" data-f="${f.id}"><span class="t">${esc(f.name)}</span><span class="x">${f.type}</span>
      <button data-s="${f.id}" title="suppress">◐</button><button data-d="${f.id}" title="delete">✕</button></div>`).join("")
    : `<div class="muted">Empty. Sketch (S), use the ribbon, the command line, or ask the agent.</div>`;
  $$(".feat").forEach(e => e.onclick = ev => { if (ev.target.tagName === "BUTTON") return; const f = d.features.find(x => x.id === e.dataset.f);
    f.type === "sketch" ? runTool("sketch_edit", {feature: f.id}) : editFeature(f); });
  $$("[data-s]").forEach(b => b.onclick = () => runTool("suppress_feature", {feature: b.dataset.s, on: !d.features.find(f => f.id === b.dataset.s).suppressed}));
  $$("[data-d]").forEach(b => b.onclick = () => runTool("delete_feature", {feature: b.dataset.d}));
  const p = st.properties || {};
  $("#props").innerHTML = d ? [["Part", d.name], ["Material", d.material], ["Mass", p.mass_kg != null ? (PREFS.units === "in" ? (p.mass_kg * 2.20462).toFixed(4) + " lb" : p.mass_kg + " kg") : "–"],
    ["Volume", p.volume_mm3 != null ? (p.volume_mm3 / U() ** 3).toFixed(2) + ` ${PREFS.units}³` : "–"], ["BBox", (p.bbox || []).map(v => (v / U()).toFixed(2)).join(" × ")], ["Faces", p.faces ?? "–"]]
    .map(([k, v]) => `<span>${k}</span><span>${esc(v)}</span>`).join("") : "";
  const m = (d && d.meta) || {}, rows = [];
  if (m.requirements) for (const [k, v] of Object.entries(m.requirements)) rows.push([k, v]);
  if (m.fits) for (const [k, v] of Object.entries(m.fits)) rows.push([k + " fit", `Ø${v.nominal} ${v.shaft}`]);
  if (m.bearings) rows.push(["bearings", m.bearings.join(", ")]);
  if (m.analysis) rows.push(["sim", m.analysis.pass ? "PASS" : "FAIL"]);
  $("#meta").innerHTML = rows.map(([k, v]) => `<span>${esc(k)}</span><span>${esc(v)}</span>`).join("");
  if (st.drawing_svg) { $("#drawing").innerHTML = st.drawing_svg; wireDrawing(); }
  renderAsm(st.assembly);
  SK.data = st.sketch || null; setSketchMode(!!st.sketch);
  if (st.mesh_error) toast("Geometry: " + st.mesh_error);
}
async function refresh() { render(await api("/api/state")); }

// =================================================================== results / artifacts
function showResult(r) {
  if (!r || !r.ok) return; const d = r.data, el = $("#results");
  if (r.tool === "run_dfm") {
    el.innerHTML = `<h4>DFM — score ${d.manufacturability_score}/100</h4><div class="small">${d.rules_evaluated} rule evaluations on ${d.features_checked} features · ${d.red} red · ${d.yellow} yellow</div>` +
      d.flags.map(f => `<div class="flag ${f.severity}"><b>${esc(f.rule_id)}</b> ${esc(f.name)} <span class="muted">(${esc((f.features || [f.feature]).join(", "))})</span><br>${esc(f.description || "")}<br><i>${esc(f.suggestion || "")}</i></div>`).join("");
    tab("results");
  } else if (r.tool === "assembly_bom") {
    showModal(`<h3>Bill of materials</h3><table><tr><th>#</th><th>Part</th><th>Material</th><th>Qty</th><th>Mass</th></tr>${d.map(x => `<tr><td>${x.item}</td><td>${esc(x.part)}</td><td>${esc(x.material)}</td><td>${x.qty}</td><td>${x.mass_kg_total} kg</td></tr>`).join("")}</table><div class="row" style="justify-content:flex-end"><button onclick="document.querySelector('#modal').style.display='none'">Close</button></div>`);
  } else if (!["mesh_for_view", "list_faces", "sketch_state"].includes(r.tool) && r.tool && !r.tool.startsWith("sketch_") && d && typeof d === "object") {
    const clean = JSON.parse(JSON.stringify(d, (k, v) => k.startsWith("_") ? undefined : v));
    el.innerHTML = `<h4>${esc(r.tool)} <span class="muted">[[CALC:${r.call_id}]]</span></h4><div>${esc(r.summary)}</div><pre style="margin-top:8px">${esc(JSON.stringify(clean, null, 1))}</pre>`;
    if (["shaft_analysis", "fea_static", "thermal_fea", "measure", "iso_fit", "plan_route", "assembly_interference", "bearing_select", "synthesize_shaft"].includes(r.tool)) tab("results");
  }
}
async function showArtifacts(arts) {
  if (!arts || !arts.length) return;
  const all = await api("/api/artifacts");
  $("#arts").innerHTML = all.map(a => `<a href="/api/artifact/${a.id}" target="_blank">${esc(a.title)}</a>`).join(" · ");
  const nc = arts.filter(a => a.kind === "gcode").pop();
  if (nc) $("#gcode").textContent = await (await fetch(`/api/artifact/${nc.id}/text`)).text();
}

// =================================================================== tools & forms
async function runTool(name, args = {}, quiet) {
  try {
    const out = await api("/api/tool", {name, args}); const r = out.result;
    if (!quiet || !r.ok) toast(r.ok ? `${r.tool}: ${r.summary || "ok"}` : `${r.tool} failed: ${r.error.message}`);
    render(out.state); showResult(r); if (r.artifact) showArtifacts([r.artifact]); logLine(r);
    if (["make_drawing", "section_view"].includes(r.tool) && r.ok) tab("drawing"); if (r.tool === "generate_gcode" && r.ok) tab("gcode");
    return r;
  } catch (e) { toast(e.message); }
}
function field(name, sch, val) {
  const t = sch.type || (sch.anyOf ? (sch.anyOf.find(x => x.type !== "null") || {}).type : "string") || "string";
  const v = val ?? sch.default ?? "";
  if (t === "boolean") return `<label><input type="checkbox" data-k="${name}" data-t="boolean" ${v ? "checked" : ""} style="width:auto"> ${name}</label>`;
  const obj = t === "array" || t === "object" || (typeof v === "object" && v !== null);
  return `<label>${name}${sch.default === undefined && !sch.anyOf ? " *" : ""}</label><input data-k="${name}" data-t="${obj ? "json" : t}" value="${esc(obj ? JSON.stringify(v === "" ? (t === "array" ? [] : {}) : v) : v)}">`;
}
function showModal(html) { $("#mbox").innerHTML = html; $("#modal").style.display = "flex"; }
$("#modal").onclick = e => { if (e.target.id === "modal") $("#modal").style.display = "none"; };
function openForm(tool, preset = {}, onRun) {
  if (!tool) return; const props = tool.input_schema.properties || {};
  showModal(`<h3 style="margin:0 0 4px">${tool.name}</h3><div class="d">${esc(tool.description)}</div>` + Object.entries(props).map(([k, s]) => field(k, s, preset[k])).join("") +
    `<div class="row" style="margin-top:14px;justify-content:flex-end"><button id="mx">Cancel</button><button class="pri" id="mr">Run</button></div>`);
  $("#mx").onclick = () => $("#modal").style.display = "none";
  $("#mr").onclick = () => {
    const args = {};
    $$("#mbox [data-k]").forEach(i => { const t = i.dataset.t, k = i.dataset.k; if (t === "boolean") { args[k] = i.checked; return; } if (i.value === "") return;
      if (t === "number" || t === "integer") args[k] = Number(i.value); else if (t === "json") { try { args[k] = JSON.parse(i.value); } catch { args[k] = i.value; } }
      else args[k] = /^-?\d+(\.\d+)?$/.test(i.value) && !["plane", "name", "material", "type", "text", "path", "fmt", "operation", "axis", "symbol", "sheet"].includes(k) ? Number(i.value) : i.value; });
    $("#modal").style.display = "none"; onRun ? onRun(args) : runTool(tool.name, args);
  };
}
function editFeature(f) {
  const tool = {name: "edit " + f.id, description: `Edit parameters of ${f.name} (${f.type}). The model regenerates parametrically.`,
    input_schema: {properties: Object.fromEntries(Object.entries(f.params).map(([k, v]) => [k, {type: typeof v === "number" ? "number" : typeof v === "boolean" ? "boolean" : (v && typeof v === "object") ? "object" : "string", default: v}]))}};
  openForm(tool, f.params, args => runTool("edit_parameter", {feature: f.id, params: args}));
}
const CATS = [["model", "Model"], ["sketch", "Sketch"], ["assembly", "Assembly"], ["library", "Library"], ["intent", "Intent"], ["simulate", "Simulate"], ["dfm", "DFM"], ["draft", "Draft"], ["cam", "CAM"], ["view", "Inspect"], ["workflow", "Workflows"]];
const inCat = (t, c) => c === "sketch" ? t.name.startsWith("sketch_") : c === "assembly" ? t.name.startsWith("assembly_") :
  c === "model" ? t.category === "model" && !t.name.startsWith("sketch_") && !t.name.startsWith("assembly_") : t.category === c;
function ribbon(cat) {
  $$("#rtabs button").forEach(b => b.classList.toggle("on", b.dataset.c === cat));
  $("#rtools").innerHTML = TOOLS.filter(t => inCat(t, cat)).map(t => `<button data-t="${t.name}" title="${esc(t.description)}">${t.name.replace(/^(sketch|assembly)_/, "").replaceAll("_", " ")}</button>`).join("") +
    (cat === "workflow" ? `<button data-w="design_shaft_e2e">▶ shaft: brief → model → sim → DFM → drawing → G-code</button><button data-w="analyze_and_manufacture">▶ analyse & manufacture current part</button>` : "");
  $$("#rtools [data-t]").forEach(b => b.onclick = () => { const t = T(b.dataset.t); Object.keys(t.input_schema.properties || {}).length ? openForm(t) : runTool(t.name, {}); });
  $$("#rtools [data-w]").forEach(b => b.onclick = () => { const p = b.dataset.w === "design_shaft_e2e" ? prompt("Design brief", "Develop a shaft which can handle 27000 rpm, 7.5 kW, 1.5 kg impeller, 4140 steel") : "";
    if (p !== null) ask(`run ${b.dataset.w} ${p}`); });
}

// =================================================================== sketch mode
const svg = $("#sketch");
function setSketchMode(on) {
  const was = SK.on; SK.on = on; svg.toggleAttribute("hidden", !on); $("#skbar").hidden = !on; $("#vbar").style.display = on ? "none" : "flex";
  if (on && !was) { SK.sel = []; SK.pending = []; fitSketch(); }
  if (on) drawSketch();
}
function fitSketch() {
  const P = Object.values(SK.data?.points || {}); const W = svg.clientWidth || 800, H = svg.clientHeight || 600;
  if (!P.length) { SK.view = {cx: 50, cy: 30, s: Math.min(W, H) / 180}; return; }
  const xs = P.map(p => p[0]), ys = P.map(p => p[1]); const w = Math.max(...xs) - Math.min(...xs) || 50, h = Math.max(...ys) - Math.min(...ys) || 50;
  SK.view = {cx: (Math.max(...xs) + Math.min(...xs)) / 2, cy: (Math.max(...ys) + Math.min(...ys)) / 2, s: 0.7 * Math.min(W / w, H / h)};
}
const w2s = (u, v) => [svg.clientWidth / 2 + (u - SK.view.cx) * SK.view.s, svg.clientHeight / 2 - (v - SK.view.cy) * SK.view.s];
const s2w = (x, y) => [SK.view.cx + (x - svg.clientWidth / 2) / SK.view.s, SK.view.cy - (y - svg.clientHeight / 2) / SK.view.s];
function snapPt(x, y) {
  for (const [k, p] of Object.entries(SK.data?.points || {})) { const [sx, sy] = w2s(...p); if (Math.hypot(sx - x, sy - y) < 9) return {u: p[0], v: p[1], id: k}; }
  const [u, v] = s2w(x, y), g = Number(PREFS.snap) || 0; return g ? {u: Math.round(u / g) * g, v: Math.round(v / g) * g} : {u, v};
}
function drawSketch() {
  if (!SK.on) return; const D = SK.data || {points: {}, entities: {}, constraints: []}, W = svg.clientWidth, H = svg.clientHeight, s = SK.view.s;
  const out = [];
  let step = 10 ** Math.ceil(Math.log10(12 / s)); if (step * s < 12) step *= 2;
  const [u0, v1] = s2w(0, 0), [u1, v0] = s2w(W, H);
  for (let u = Math.floor(u0 / step) * step; u < u1; u += step) { const [x] = w2s(u, 0); out.push(`<line x1="${x}" y1="0" x2="${x}" y2="${H}" stroke="var(--line)" stroke-width="${Math.abs(u) < 1e-9 ? 1.4 : .5}"/>`); }
  for (let v = Math.floor(v0 / step) * step; v < v1; v += step) { const [, y] = w2s(0, v); out.push(`<line x1="0" y1="${y}" x2="${W}" y2="${y}" stroke="var(--line)" stroke-width="${Math.abs(v) < 1e-9 ? 1.4 : .5}"/>`); }
  const selS = new Set(SK.sel), P = D.points;
  for (const [k, e] of Object.entries(D.entities)) {
    const sel = selS.has(k), cons = (D.construction || []).includes(k);
    const st = `stroke="${sel ? "#ff8a3d" : cons ? "#8a94a6" : "#4f8cff"}" stroke-width="${sel ? 3 : 2}" fill="none" ${cons ? 'stroke-dasharray="6 4"' : ""} data-e="${k}" class="ent"`;
    if (e.type === "line") { const [a, b] = [w2s(...P[e.p]), w2s(...P[e.q])]; out.push(`<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" ${st}/>`, `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="transparent" stroke-width="12" data-e="${k}" class="ent"/>`); }
    else if (e.type === "circle") { const c = w2s(...P[e.c]); out.push(`<circle cx="${c[0]}" cy="${c[1]}" r="${e.r * s}" ${st}/>`, `<circle cx="${c[0]}" cy="${c[1]}" r="${e.r * s}" stroke="transparent" stroke-width="12" fill="none" data-e="${k}" class="ent"/>`); }
    else if (e.type === "arc") { const [a, b] = [w2s(...P[e.s]), w2s(...P[e.e])], c = P[e.c];
      let a0 = Math.atan2(P[e.s][1] - c[1], P[e.s][0] - c[0]), a1 = Math.atan2(P[e.e][1] - c[1], P[e.e][0] - c[0]); if (a1 <= a0) a1 += 2 * Math.PI;
      out.push(`<path d="M${a[0]},${a[1]} A${e.r * s},${e.r * s} 0 ${a1 - a0 > Math.PI ? 1 : 0} 0 ${b[0]},${b[1]}" ${st}/>`); }
  }
  // constraint glyphs & dimensions
  const used = {};
  for (const c of D.constraints || []) {
    if (c.auto) continue; const r = c.refs, e0 = D.entities[r[0]]; let at = null, txt = "";
    const mid = id => { const e = D.entities[id]; if (!e) return P[id]; if (e.type === "line") return [(P[e.p][0] + P[e.q][0]) / 2, (P[e.p][1] + P[e.q][1]) / 2]; return P[e.c]; };
    const g = {horizontal: "H", vertical: "V", parallel: "∥", perpendicular: "⊥", tangent: "T", equal: "=", concentric: "◎", coincident: "•", fix: "⚓", point_on_line: "∈", point_on_circle: "∈", midpoint: "M", symmetric: "S"}[c.type];
    if (["length", "distance", "radius", "diameter", "angle", "hdistance", "vdistance"].includes(c.type)) {
      at = r.length === 2 && !D.entities[r[0]] ? [(P[r[0]][0] + P[r[1]][0]) / 2, (P[r[0]][1] + P[r[1]][1]) / 2] : mid(r[0]);
      const val = c.type === "angle" ? `${c.value}°` : (c.type === "diameter" ? "Ø" : c.type === "radius" ? "R" : "") + (Number(c.value) / U()).toFixed(PREFS.units === "in" ? 3 : 2).replace(/\.?0+$/, "");
      txt = `<tspan data-dim="${c.id}" class="dim">${val}</tspan>`;
    } else if (g) { at = mid(r[0]); txt = g; }
    if (!at) continue; const key = at.map(v => v.toFixed(2)).join(); used[key] = (used[key] || 0) + 1;
    const [x, y] = w2s(...at); out.push(`<text x="${x + 6 + 12 * (used[key] - 1)}" y="${y - 8}" font-size="12" fill="${txt.includes("dim") ? "#3ecf8e" : "#f5b545"}" style="cursor:${txt.includes("dim") ? "pointer" : "default"}">${txt}</text>`);
  }
  for (const [k, p] of Object.entries(P)) { const [x, y] = w2s(...p); out.push(`<circle cx="${x}" cy="${y}" r="${selS.has(k) ? 5 : 3.5}" fill="${selS.has(k) ? "#ff8a3d" : "#d8dee9"}" data-p="${k}" class="pt"/>`); }
  // rubber band
  if (SK.pending.length && SK.mouse) {
    const m = snapPt(...SK.mouse), a = w2s(SK.pending[0].u, SK.pending[0].v), b = w2s(m.u, m.v);
    if (SK.tool === "line") out.push(`<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="#4f8cff" stroke-dasharray="4 3"/>`);
    if (SK.tool === "rect") out.push(`<rect x="${Math.min(a[0], b[0])}" y="${Math.min(a[1], b[1])}" width="${Math.abs(b[0] - a[0])}" height="${Math.abs(b[1] - a[1])}" fill="none" stroke="#4f8cff" stroke-dasharray="4 3"/>`);
    if (SK.tool === "circle") out.push(`<circle cx="${a[0]}" cy="${a[1]}" r="${Math.hypot(b[0] - a[0], b[1] - a[1])}" fill="none" stroke="#4f8cff" stroke-dasharray="4 3"/>`);
    if (SK.tool === "arc" && SK.pending.length >= 1) out.push(`<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="#8a94a6" stroke-dasharray="2 3"/>`);
    out.push(`<text x="${b[0] + 10}" y="${b[1] + 16}" font-size="11" fill="var(--mut)">${(m.u / U()).toFixed(2)}, ${(m.v / U()).toFixed(2)}${SK.tool === "line" || SK.tool === "circle" ? "  L " + (Math.hypot(m.u - SK.pending[0].u, m.v - SK.pending[0].v) / U()).toFixed(2) : ""}</text>`);
  }
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.innerHTML = out.join("");
  const so = D.solve || {}; $("#skStatus").innerHTML = `${SK.data?.editing ? "editing " + SK.data.editing + " · " : ""}<b style="color:${so.fully_constrained ? "var(--ok)" : so.ok === false ? "var(--bad)" : "var(--warn)"}">${esc(so.status || "empty")}</b> · ${D.loops ?? 0} loop(s) · area ${((D.area_mm2 || 0) / U() ** 2).toFixed(2)} ${PREFS.units}² · sel ${SK.sel.join(",") || "–"}`;
  svg.querySelectorAll("[data-dim]").forEach(t => t.addEventListener("click", ev => { ev.stopPropagation(); const c = D.constraints.find(x => x.id === t.dataset.dim);
    const nv = prompt(`New value for ${c.type} (${c.type === "angle" ? "deg" : PREFS.units})`, c.type === "angle" ? c.value : (c.value / U()));
    if (nv !== null) runTool("sketch_set_dimension", {constraint_id: c.id, value: c.type === "angle" ? Number(nv) : toMM(nv)}, true); }));
}
svg.addEventListener("wheel", e => { e.preventDefault(); const [u, v] = s2w(e.offsetX, e.offsetY); SK.view.s *= e.deltaY < 0 ? 1.15 : 1 / 1.15;
  const [u2, v2] = s2w(e.offsetX, e.offsetY); SK.view.cx += u - u2; SK.view.cy += v - v2; drawSketch(); }, {passive: false});
let pan = null;
svg.addEventListener("pointerdown", e => {
  if (e.button === 1 || e.button === 2) { pan = [e.clientX, e.clientY, SK.view.cx, SK.view.cy]; return; }
  const t = e.target;
  if (SK.tool === "select") {
    const id = t.dataset.p || t.dataset.e;
    if (t.dataset.p) SK.drag = {id: t.dataset.p, moved: false};
    if (!e.shiftKey && !e.ctrlKey) SK.sel = [];
    if (id) { const i = SK.sel.indexOf(id); i >= 0 ? SK.sel.splice(i, 1) : SK.sel.push(id); }
    drawSketch(); return;
  }
  const p = snapPt(e.offsetX, e.offsetY); SK.pending.push(p); sketchClick();
});
svg.addEventListener("pointermove", e => {
  SK.mouse = [e.offsetX, e.offsetY]; const [u, v] = s2w(e.offsetX, e.offsetY); $("#coords").textContent = `u ${fmtL(u)}  v ${fmtL(v)}`;
  if (pan) { SK.view.cx = pan[2] - (e.clientX - pan[0]) / SK.view.s; SK.view.cy = pan[3] + (e.clientY - pan[1]) / SK.view.s; drawSketch(); return; }
  if (SK.drag) { SK.drag.moved = true; const p = snapPt(e.offsetX, e.offsetY); SK.data.points[SK.drag.id] = [p.u, p.v]; drawSketch(); return; }
  if (SK.pending.length) drawSketch();
});
svg.addEventListener("pointerup", async () => {
  pan = null;
  if (SK.drag && SK.drag.moved) { const [x, y] = SK.data.points[SK.drag.id]; await runTool("sketch_move_point", {point: SK.drag.id, x, y}, true); }
  SK.drag = null;
});
svg.addEventListener("contextmenu", e => { e.preventDefault(); SK.pending = []; drawSketch(); });
async function sketchClick() {
  const P = SK.pending, t = SK.tool;
  if (t === "line" && P.length === 2) { const [a, b] = P; await runTool("sketch_line", {x1: a.u, y1: a.v, x2: b.u, y2: b.v}, true); SK.pending = [b]; }
  if (t === "rect" && P.length === 2) { const [a, b] = P; await runTool("sketch_rect", {x0: Math.min(a.u, b.u), y0: Math.min(a.v, b.v), x1: Math.max(a.u, b.u), y1: Math.max(a.v, b.v)}, true); SK.pending = []; }
  if (t === "circle" && P.length === 2) { const [a, b] = P; await runTool("sketch_circle", {cx: a.u, cy: a.v, r: Math.hypot(b.u - a.u, b.v - a.v)}, true); SK.pending = []; }
  if (t === "arc" && P.length === 3) { const [c, s, e] = P; const r = Math.hypot(s.u - c.u, s.v - c.v), ang = Math.atan2(e.v - c.v, e.u - c.u);
    await runTool("sketch_arc", {cx: c.u, cy: c.v, sx: s.u, sy: s.v, ex: c.u + r * Math.cos(ang), ey: c.v + r * Math.sin(ang)}, true); SK.pending = []; }
  drawSketch();
}
function skTool(k) { SK.tool = k; SK.pending = []; $$("#skTools button").forEach(b => b.classList.toggle("on", b.dataset.k === k)); svg.style.cursor = k === "select" ? "default" : "crosshair"; drawSketch(); }
$$("#skTools button").forEach(b => b.onclick = () => skTool(b.dataset.k));
$$("#skCons button").forEach(b => b.onclick = () => applyConstraint(b.dataset.c));
async function applyConstraint(c) {
  const D = SK.data, sel = SK.sel, ents = sel.filter(id => D.entities[id]), pts = sel.filter(id => D.points[id]);
  const type = id => D.entities[id]?.type;
  if (c === "dim") {
    if (ents.length === 1 && type(ents[0]) === "line") { const e = D.entities[ents[0]], L = Math.hypot(D.points[e.q][0] - D.points[e.p][0], D.points[e.q][1] - D.points[e.p][1]);
      const v = prompt(`Length (${PREFS.units})`, (L / U()).toFixed(3)); if (v !== null) await runTool("sketch_constrain", {type: "length", refs: ents, value: toMM(v)}); }
    else if (ents.length === 1) { const v = prompt(`Diameter (${PREFS.units})`, (2 * D.entities[ents[0]].r / U()).toFixed(3)); if (v !== null) await runTool("sketch_constrain", {type: "diameter", refs: ents, value: toMM(v)}); }
    else if (pts.length === 2) { const [a, b] = pts.map(p => D.points[p]); const v = prompt(`Distance (${PREFS.units})`, (Math.hypot(b[0] - a[0], b[1] - a[1]) / U()).toFixed(3)); if (v !== null) await runTool("sketch_constrain", {type: "distance", refs: pts, value: toMM(v)}); }
    else if (ents.length === 2) { const v = prompt("Angle (deg)", "90"); if (v !== null) await runTool("sketch_constrain", {type: "angle", refs: ents, value: Number(v)}); }
    else toast("Dim: select 1 line (length), 1 circle/arc (Ø), 2 points (distance) or 2 lines (angle)");
  } else if (c === "fix") { for (const p of pts) await runTool("sketch_constrain", {type: "fix", refs: [p]}, true); }
  else if (["horizontal", "vertical"].includes(c)) { if (ents.length) for (const l of ents) await runTool("sketch_constrain", {type: c, refs: [l]}, true);
    else if (pts.length === 2) await runTool("sketch_constrain", {type: c === "horizontal" ? "vdistance" : "hdistance", refs: pts, value: 0}); }
  else if (c === "coincident") { if (pts.length === 2) await runTool("sketch_constrain", {type: "coincident", refs: pts});
    else if (pts.length === 1 && ents.length === 1) await runTool("sketch_constrain", {type: type(ents[0]) === "line" ? "point_on_line" : "point_on_circle", refs: [pts[0], ents[0]]}); else toast("Select 2 points, or a point and a curve"); }
  else if (ents.length === 2) await runTool("sketch_constrain", {type: c, refs: ents});
  else toast(`${c}: select two entities`);
  SK.sel = []; drawSketch();
}
$("#skCancel").onclick = () => { if (confirm("Discard the active sketch?")) runTool("sketch_cancel", {}, true); };
$("#skFinish").onclick = () => openForm({name: "Finish sketch", description: "Apply the sketch profile to the part.", input_schema: {properties: {
  operation: {type: "string", default: SK.data?.editing ? "update" : "extrude"}, distance: {type: "number", default: 10}, angle: {type: "number", default: 360}, axis: {type: "string", default: "U"}, symmetric: {type: "boolean", default: false}}}},
  {}, a => { a.operation = String(a.operation); if (a.distance) a.distance = toMM(a.distance); if (a.operation === "update") a.operation = "extrude"; runTool("sketch_finish", a); });

// =================================================================== assembly
function renderAsm(a) {
  $("#comps").innerHTML = a ? a.components.map(c => `<div class="feat"><span class="t">${c.id} · ${esc(c.name)}</span><span class="x">${c.fixed ? "fixed" : ""}</span>
    <button data-ce="${c.id}" title="edit part">✎</button><button data-cd="${c.id}" title="remove">✕</button></div>`).join("") : `<div class="muted">No components. Model a part, then “Insert current part”.</div>`;
  $("#mates").innerHTML = a ? (a.mates.map(m => `<div class="feat"><span class="t">${m.id} ${m.type}</span><span class="x">${m.a}↔${m.b || ""}</span><button data-cd="${m.id}">✕</button></div>`).join("") || `<div class="muted">No mates (Assembly ▸ mate).</div>`) : "";
  $$("[data-cd]").forEach(b => b.onclick = () => runTool("assembly_delete", {item: b.dataset.cd}));
  $$("[data-ce]").forEach(b => b.onclick = () => { setMode("part"); runTool("assembly_edit_part", {component: b.dataset.ce}); });
}
function setMode(m) { MODE = m; $$("#mode button").forEach(b => b.classList.toggle("on", b.dataset.m === m)); $("#partPanel").hidden = m !== "part"; $("#asmPanel").hidden = m !== "asm";
  lastBox = null; asmCount = -1; SEL = []; renderSelPanel(); if (STATE) render(STATE); ribbon(m === "asm" ? "assembly" : "model"); }
$$("#mode button").forEach(b => b.onclick = () => setMode(b.dataset.m));
$("#bAsmAdd").onclick = () => runTool("assembly_add", {source: "current"});
$("#bClash").onclick = () => runTool("assembly_interference"); $("#bBom").onclick = () => runTool("assembly_bom");
$("#bAsmStep").onclick = async () => { const r = await runTool("assembly_export", {fmt: "step"}); if (r?.artifact) location.href = "/api/artifact/" + r.artifact.id; };

// =================================================================== drawing editor
let annSel = null;
function wireDrawing() {
  const s = $("#drawing svg"); if (!s) return;
  s.querySelectorAll(".ann").forEach(g => {
    g.addEventListener("pointerdown", e => {
      e.preventDefault(); $$("#drawing .ann").forEach(x => x.classList.remove("sel")); g.classList.add("sel"); annSel = g.dataset.id;
      if (g.dataset.id.startsWith("NOTE")) return;
      const ctm = s.getScreenCTM().inverse(), p0 = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm);
      const move = ev => { const p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(ctm); g.setAttribute("transform", `translate(${p.x - p0.x},${p.y - p0.y})`); g._d = [p.x - p0.x, p.y - p0.y]; };
      const up = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up);
        if (g._d && Math.hypot(...g._d) > 0.3) runTool("drawing_move", {annotation: g.dataset.id, dx: g._d[0], dy: g._d[1]}, true); };
      addEventListener("pointermove", move); addEventListener("pointerup", up);
    });
    g.addEventListener("dblclick", () => {
      const id = g.dataset.id, args = {annotation: id};
      if (id.startsWith("NOTE")) { const t = prompt("Note text", g.textContent.replace(/^\d+\.\s*/, "")); if (t === null) return; args.text = t; }
      else if (id.startsWith("GDT")) { const t = prompt("Tolerance (mm)"); if (t === null) return; args.tolerance = Number(t); const d = prompt("Datums (space separated, blank = keep)"); if (d) args.datums = d.trim().split(/\s+/); }
      else if (id.startsWith("RA")) { const t = prompt("Ra (µm)"); if (t === null) return; args.ra = Number(t); }
      else if (id.startsWith("DAT")) { const t = prompt("Datum letter"); if (t === null) return; args.letter = t.toUpperCase(); }
      else { const t = prompt("Dimension text (blank = keep)"); const tol = prompt("Tolerance text, e.g. ±0.05 or H7 (blank = keep)"); if (t === null && tol === null) return; if (t) args.text = t; if (tol) args.tol = tol; }
      runTool("drawing_edit", args);
    });
  });
}

// =================================================================== agent chat
function md(s) { return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>").replace(/\[\[(\w+):([\w.\-]+)\]\]/g, '<span class="acc" style="font-size:11px">[$1:$2]</span>'); }
async function ask(text) {
  if (!text.trim()) return; const chat = $("#chat"); tab("agent");
  chat.insertAdjacentHTML("beforeend", `<div class="m u">${esc(text)}</div><div class="m a" id="pending">Working… (routing → planning → tools)</div>`); chat.scrollTop = 1e9;
  try {
    const r = await api("/api/agent", {message: text}); $("#pending").remove(); const v = r.verification || {};
    const arts = (r.artifacts || []).map(a => `<a href="/api/artifact/${a.id}" target="_blank">${esc(a.title)}</a>`).join("");
    chat.insertAdjacentHTML("beforeend", `<div class="m a">${md(r.answer)}${arts ? `<div class="arts">${arts}</div>` : ""}<div class="ver" style="color:${v.ok ? "var(--ok)" : "var(--warn)"}">verifier: ${v.ok ? "✓ grounded" : "⚠ " + esc(JSON.stringify({ungrounded: v.ungrounded_numbers, missing: v.missing_checks, bad_refs: v.bad_refs}))} · route: ${r.route} · ${v.tool_calls ?? 0} tool calls</div></div>`);
    chat.scrollTop = 1e9; render(r.state); showArtifacts(r.artifacts);
    const last = [...(r.calls || [])].reverse().find(c => ["run_dfm", "shaft_analysis", "fea_static", "thermal_fea"].includes(c.tool));
    if (last) showResult(await api("/api/result/" + last.call_id)); loadLog();
  } catch (e) { $("#pending").textContent = "Error: " + e.message; }
}
$("#send").onclick = () => { ask($("#q").value); $("#q").value = ""; };
$("#q").onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("#send").click(); };

// =================================================================== command line
const hist = []; let hi = 0;
$("#cmd").onkeydown = async e => {
  if (e.key === "ArrowUp") { hi = Math.max(0, hi - 1); $("#cmd").value = hist[hi] || ""; return; }
  if (e.key === "ArrowDown") { hi = Math.min(hist.length, hi + 1); $("#cmd").value = hist[hi] || ""; return; }
  if (e.key !== "Enter") return; const v = $("#cmd").value.trim(); if (!v) return; hist.push(v); hi = hist.length; $("#cmd").value = "";
  const r = await api("/api/agent", {message: v}); render(r.state); toast(r.answer.split("\n")[0].replace(/\[\[.*?\]\]/g, "")); showArtifacts(r.artifacts); loadLog();
  if (r.route === "help") { tab("log"); $("#log").textContent = r.answer; }
  const lc = [...(r.calls || [])].reverse().find(c => c.ok); if (lc) showResult(await api("/api/result/" + lc.call_id));
};
$("#cmd").oninput = () => { const w = $("#cmd").value.split(" ")[0]; const t = TOOLS.find(t => t.name === w || t.aliases.includes(w));
  $("#cmdhint").textContent = t ? t.name + "(" + Object.keys(t.input_schema.properties || {}).join(", ") + ")" : ""; };
function logLine(r) { $("#log").textContent = `${r.call_id} ${r.ok ? "✓" : "✗"} ${r.tool} ${r.summary || r.error?.message || ""} (${r.ms.toFixed(0)} ms)\n` + $("#log").textContent; }
async function loadLog() { const l = await api("/api/log"); $("#log").textContent = l.reverse().map(r => `${r.call_id} ${r.ok ? "✓" : "✗"} ${r.tool} — ${r.summary || r.error?.message || ""} (${r.ms.toFixed(0)} ms)`).join("\n"); }
function tab(p) { $$("#ptabs button").forEach(b => b.classList.toggle("on", b.dataset.p === p)); $$(".pane").forEach(e => e.classList.toggle("on", e.id === "p-" + p)); }
$$("#ptabs button").forEach(b => b.onclick = () => tab(b.dataset.p));

// =================================================================== file menu
$("#bNew").onclick = () => openForm(T("new_document"), {name: "Part1", material: PREFS.material}, a => { lastBox = null; runTool("new_document", a); });
$("#bSave").onclick = () => location.href = "/api/save";
$("#bOpen").onclick = () => $("#fOpen").click();
$("#fOpen").onchange = async e => { const fd = new FormData(); fd.append("file", e.target.files[0]); lastBox = null; render(await (await fetch("/api/open", {method: "POST", body: fd})).json()); e.target.value = ""; };
$("#bImport").onclick = () => $("#fImport").click();
$("#fImport").onchange = async e => { const fd = new FormData(); fd.append("file", e.target.files[0]); lastBox = null;
  const out = await (await fetch("/api/import", {method: "POST", body: fd})).json(); const r = out.result;
  toast(r.ok ? `${r.tool}: ${r.summary}` : `Import failed: ${r.error?.message}`); render(out.state); e.target.value = ""; };
$$("[data-x]").forEach(b => b.onclick = async () => { const r = await runTool("export_model", {fmt: b.dataset.x}); if (r?.artifact) location.href = "/api/artifact/" + r.artifact.id; });
$("#bDxf").onclick = async () => { const r = await runTool("export_drawing", {fmt: "dxf"}); if (r?.artifact) location.href = "/api/artifact/" + r.artifact.id; };
$("#bUndo").onclick = () => runTool("undo", {}, true); $("#bRedo").onclick = () => runTool("redo", {}, true);

// =================================================================== preferences & hotkeys
$("#bPrefs").onclick = () => {
  showModal(`<h3>Preferences</h3>
  <label>Display units</label><select id="pfU"><option value="mm">Millimetres (mm)</option><option value="in">Inches (in)</option></select>
  <label>Theme</label><select id="pfT"><option value="dark">Dark</option><option value="light">Light</option></select>
  <label>Default material for new parts</label><input id="pfM" value="${esc(PREFS.material)}">
  <label>Sketch grid snap (mm, 0 = off)</label><input id="pfS" type="number" step="0.1" value="${PREFS.snap}">
  <label>Display mesh tolerance (mm)</label><input id="pfTol" type="number" step="0.01" value="${PREFS.tolerance}">
  <div class="d" style="margin-top:8px">AI runtime: <b>${esc(STATE?.runtime || "")}</b> — set ANTHROPIC_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY before launching, or leave unset for the offline deterministic agent.</div>
  <div class="row" style="justify-content:flex-end;margin-top:14px"><button id="pfC">Cancel</button><button class="pri" id="pfOk">Save</button></div>`);
  $("#pfU").value = PREFS.units; $("#pfT").value = PREFS.theme; $("#pfC").onclick = () => $("#modal").style.display = "none";
  $("#pfOk").onclick = async () => { PREFS = {...PREFS, units: $("#pfU").value, theme: $("#pfT").value, material: $("#pfM").value, snap: Number($("#pfS").value), tolerance: Number($("#pfTol").value)};
    localStorage.setItem("arcloop.prefs", JSON.stringify(PREFS)); document.body.classList.toggle("light", PREFS.theme === "light"); setBg();
    await api("/api/prefs", PREFS); $("#modal").style.display = "none"; render(STATE); };
};
const KEYS = [["Ctrl+Z / Ctrl+Y", "Undo / redo"], ["Ctrl+S", "Save"], ["Ctrl+N", "New part"], ["Ctrl+I", "Import"], ["F", "Fit view"], ["1 2 3 4", "Iso / front / top / right"],
  ["S", "Sketch (on selected face, else choose plane)"], ["L R C A", "Sketch: line / rect / circle / arc"], ["D", "Sketch: dimension selection"], ["H V", "Sketch: horizontal / vertical"],
  ["Esc", "Cancel tool / clear selection"], ["M", "Measure selection"], ["Del", "Delete selected annotation / feature"], ["W / E", "Wireframe / edges"], ["X", "Section plane"], ["/", "Focus command line"], ["?", "This help"]];
$("#bKeys").onclick = () => showModal(`<h3>Keyboard shortcuts</h3><table>${KEYS.map(([k, d]) => `<tr><td><kbd>${k}</kbd></td><td>${d}</td></tr>`).join("")}</table>`);
document.addEventListener("keydown", e => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) { if (e.key === "Escape") document.activeElement.blur(); return; }
  const k = e.key.toLowerCase(), C = e.ctrlKey || e.metaKey;
  if (C && k === "z") { e.preventDefault(); return runTool("undo", {}, true); }
  if (C && (k === "y" || (e.shiftKey && k === "z"))) { e.preventDefault(); return runTool("redo", {}, true); }
  if (C && k === "s") { e.preventDefault(); return $("#bSave").click(); }
  if (C && k === "n") { e.preventDefault(); return $("#bNew").click(); }
  if (C && k === "i") { e.preventDefault(); return $("#bImport").click(); }
  if (C) return;
  if (e.key === "Escape") { if (SK.on) { SK.pending.length ? (SK.pending = []) : skTool("select"); SK.sel = []; drawSketch(); } else { SEL = []; paintSel(); } $("#modal").style.display = "none"; return; }
  if (e.key === "?") return $("#bKeys").click();
  if (e.key === "/") { e.preventDefault(); return $("#cmd").focus(); }
  if (SK.on) { const m = {l: "line", r: "rect", c: "circle", a: "arc"}[k]; if (m) return skTool(m); if (k === "d") return applyConstraint("dim");
    if (k === "h") return applyConstraint("horizontal"); if (k === "v") return applyConstraint("vertical");
    if (e.key === "Delete" || e.key === "Backspace") { (async () => { for (const id of SK.sel) await runTool("sketch_delete", {element: id}, true); SK.sel = []; })(); } return; }
  if (e.key === "Delete") { if (annSel && $("#p-drawing").classList.contains("on")) { runTool("drawing_delete", {annotation: annSel}); annSel = null; } return; }
  ({f: () => fit("iso"), 1: () => fit("iso"), 2: () => fit("front"), 3: () => fit("top"), 4: () => fit("right"), s: () => $("#bSketch").click(), m: () => $("#bMeasure").click(),
    w: () => $("#bWire").click(), e: () => $("#bEdges").click(), x: () => $("#bSection").click()})[k]?.();
});

window.__arc = {pick, camera, ray, THREE, partGroup, get SEL() { return SEL; }, get MESH() { return MESH; }, get part() { return part; }};
// =================================================================== boot
TOOLS = await api("/api/tools");
$("#rtabs").innerHTML = CATS.map(([c, l]) => `<button data-c="${c}">${l} <span class="muted" style="font-size:10px">${TOOLS.filter(t => inCat(t, c)).length}</span></button>`).join("");
$$("#rtabs button").forEach(b => b.onclick = () => ribbon(b.dataset.c)); ribbon("model");
$("#cmdlist").innerHTML = TOOLS.flatMap(t => [t.name, ...t.aliases]).map(n => `<option value="${n} ">`).join("");
api("/api/prefs", PREFS).catch(() => 0);
refresh(); loadLog();
