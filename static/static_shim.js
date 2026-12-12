// Replaces api() in the static, server-less build (see scripts/build_static.py).
// Every draft and every answer path was computed in advance by the real Python
// pipeline and embedded as DATA, so nothing here re-implements the matching.
const KEY = "wo-demo-jobs-v1";
let JOBSTORE = null;
function jobs() {
  if (!JOBSTORE) {
    try { JOBSTORE = JSON.parse(localStorage.getItem(KEY)); } catch (e) { }
    if (!Array.isArray(JOBSTORE)) JOBSTORE = JSON.parse(JSON.stringify(DATA.seed));
  }
  return JOBSTORE;
}
function persist() { try { localStorage.setItem(KEY, JSON.stringify(JOBSTORE)); } catch (e) { } }
function now() { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); }
function totals(j) {
  j.lines.forEach(l => l.amount_sek = Math.round(l.unit_price_sek * l.qty * 100) / 100);
  j.total_sek = j.lines.reduce((s, l) => s + l.amount_sek, 0);
  j.added_sek = j.lines.filter(l => l.source === "check_question").reduce((s, l) => s + l.amount_sek, 0);
  return j;
}
function fail(status, detail) { const e = new Error(detail); e.status = status; throw e; }
function find(id) { return jobs().find(j => j.job_id === id) || fail(404, "Job not found"); }
function fromNode(node, id, createdAt, tree, path) {
  const j = JSON.parse(JSON.stringify(node.job).split("N-X").join(id));
  return Object.assign(j, { created_at: createdAt, _tree: tree, _path: path });
}

// Photos: like the server without an AI key, the "analysis" comes from the unit
// register (DATA.plants, made by the real demo stand-in), never from the image.
// The picture itself is kept small, so it fits in this browser's storage.
async function thumb(blob) {
  try {
    const bmp = await createImageBitmap(blob), k = Math.min(1, 640 / Math.max(bmp.width, bmp.height)), c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", .72);
  } catch (e) { return ""; }
}
function seenAt(plantId) {
  const ps = jobs().flatMap(j => j.photos || []).filter(p => p.plant_id === plantId && p.analysis.location);
  return ps.sort((a, b) => a.taken_at.localeCompare(b.taken_at)).pop();
}

// Per-site photo switches the manager changed in this browser.
const SITEKEY = "wo-demo-sites-v1";
let SITEPOL = {};
try { SITEPOL = JSON.parse(localStorage.getItem(SITEKEY)) || {}; } catch (e) { }
function policies() { DATA.meta.sites.forEach(s => { if (s.site_id in SITEPOL) s.photos_allowed = SITEPOL[s.site_id]; }); }
policies();
// What the site memory knows about one unit: the memory built in, plus photos taken in this browser.
function memoryOf(pid) {
  const m = JSON.parse(JSON.stringify(DATA.records[pid].memory));
  const mine = jobs().flatMap(j => (j.photos || []).map(p => ({ ...p, job_id: j.job_id }))).filter(p => p.plant_id === pid)
    .sort((a, b) => a.taken_at.localeCompare(b.taken_at));
  const last = mine.filter(p => p.analysis.location).pop();
  if (last) Object.assign(m, { location: last.analysis.location, location_date: last.taken_at.slice(0, 10), location_source: "photo",
    identity: { ...m.identity, equipment_type: last.analysis.equipment_type, manufacturer: last.analysis.manufacturer, refrigerant: last.analysis.refrigerant } });
  m.photos = mine.reverse().map(p => ({ photo_id: p.photo_id, job_id: p.job_id, date: p.taken_at.slice(0, 10), image_kept: p.image_kept, _src: p._src,
    analysed_by: p.analysed_by, location: p.analysis.location, equipment_type: p.analysis.equipment_type, condition: p.analysis.condition, checks: p.checks })).concat(m.photos);
  return m;
}
function csvCell(v) { v = String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }

async function api(path, opts = {}) {
  const method = opts.method || "GET";
  const body = opts.json || (opts.body instanceof FormData ? Object.fromEntries(opts.body.entries()) : {});
  let m;
  if (path === "/api/meta") return DATA.meta;
  if (path === "/api/catchrate") return DATA.catchrate;
  if (path === "/api/manager/jobs") return [...jobs()].sort((a, b) => b.created_at.localeCompare(a.created_at));
  if (path === "/api/demo/reset") {
    JOBSTORE = JSON.parse(JSON.stringify(DATA.seed)); persist();
    SITEPOL = {}; try { localStorage.removeItem(SITEKEY); } catch (e) { }
    DATA.meta.sites.forEach(s => s.photos_allowed = DATA.allowed[s.site_id]);
    return { ok: true };
  }
  if ((m = path.match(/^\/api\/technicians\/([\w-]+)\/recent$/))) {
    const last = {};
    for (const u of DATA.recent[m[1]] || fail(404, "Engineer not found")) last[u.plant_id] = u.last;
    for (const j of jobs()) if (j.technician_id === m[1]) last[j.plant_id] = [last[j.plant_id] || "", j.created_at.slice(0, 10)].sort().pop();
    return Object.entries(last).sort((a, b) => b[1].localeCompare(a[1])).slice(0, 8)
      .map(([plant_id, d]) => ({ plant_id, site_id: DATA.meta.sites.find(s => s.plants.some(p => p.plant_id === plant_id)).site_id, last: d }));
  }
  if ((m = path.match(/^\/api\/sites\/([\w-]+)\/memory$/))) {
    const site = DATA.meta.sites.find(s => s.site_id === m[1]) || fail(404, "Site not found");
    return { site_id: site.site_id, site_name: site.name, customer: site.customer, city: site.city, photos_allowed: site.photos_allowed,
      photo_policy_note: "", plants: site.plants.map(p => memoryOf(p.plant_id)) };
  }
  if ((m = path.match(/^\/api\/sites\/([\w-]+)\/photo-policy$/)) && method === "PUT") {
    const site = DATA.meta.sites.find(s => s.site_id === m[1]) || fail(404, "Site not found");
    SITEPOL[site.site_id] = !!body.allowed; try { localStorage.setItem(SITEKEY, JSON.stringify(SITEPOL)); } catch (e) { }
    policies(); return { site_id: site.site_id, photos_allowed: site.photos_allowed, note: "" };
  }
  if (path === "/api/billing/export" && method === "POST") {
    const ids = [...new Set(body.job_ids || [])];
    if (!ids.length) fail(400, "Choose at least one invoice");
    const js = ids.map(find);
    if (js.some(j => j.status !== "approved")) fail(400, "Only approved invoices can be exported");
    const rows = [DATA.export_columns];
    const site = id => DATA.meta.sites.find(s => s.site_id === id);
    for (const j of js) for (const l of j.lines)
      rows.push([j.job_id, (j.approved_at || "").slice(0, 10), site(j.site_id).customer, j.site_name, j.plant_name, l.code, l.description, l.qty, l.unit, l.unit_price_sek, Math.round(l.unit_price_sek * l.qty * 100) / 100]);
    const t = now(); js.forEach(j => j.exported_at = t); persist();
    return { csv: rows.map(r => r.map(csvCell).join(",")).join("\r\n") + "\r\n", jobs: js };
  }
  if (path === "/api/jobs" && method === "POST") {
    const tree = DATA.meta.demo_notes.findIndex(n => n.note === String(body.text || "").trim());
    if (tree < 0) fail(400, "This click-through demo only runs the sample jobs. Tap one above.");
    const id = "N-" + (1 + Math.max(1000, ...jobs().map(j => +j.job_id.split("-")[1] || 0)));
    const j = fromNode(DATA.trees[tree], id, now(), tree, "");
    const tech = DATA.meta.technicians.find(t => t.technician_id === body.technician_id);
    if (tech) { j.technician_id = tech.technician_id; j.technician_name = tech.name; }
    jobs().push(j); persist(); return j;
  }
  if ((m = path.match(/^\/api\/jobs\/([\w-]+)\/questions\/([\w-]+)\/answer$/))) {
    const old = find(m[1]);
    const open = old.questions.find(q => q.answer === null);
    const answered = old.questions.filter(q => q.answer !== null);
    const redo = answered.length && answered[answered.length - 1].question_id === m[2];     // undo of the last answer
    if (old._tree === undefined || old.status === "approved" || !(redo || (open && open.question_id === m[2]))) fail(400, "This question can't be answered");
    const p = (redo ? old._path.slice(0, -1) : old._path) + (body.yes ? "y" : "n");
    let node = DATA.trees[old._tree];
    for (const c of p) node = c === "y" ? node.yes : node.no;
    const j = fromNode(node, old.job_id, old.created_at, old._tree, p);
    j.technician_id = old.technician_id; j.technician_name = old.technician_name;
    JOBSTORE[JOBSTORE.indexOf(old)] = j; persist(); return j;
  }
  if ((m = path.match(/^\/api\/jobs\/([\w-]+)\/lines$/))) {
    const j = find(m[1]);
    if (j.status === "approved") fail(400, "Already approved");
    j.lines = body.lines.map(l => {
      const old = j.lines.find(o => o.code === l.code), p = DATA.meta.price_list.find(p => p.code === l.code);
      if (!p || !(l.qty > 0)) fail(400, "Invalid line: " + l.code);
      if (old && Math.abs(old.qty - l.qty) < 1e-9) return old;
      return { code: p.code, description: p.name, qty: l.qty, unit: p.unit, unit_price_sek: p.unit_price_sek, source: "manager", question_id: null };
    });
    totals(j); persist(); return j;
  }
  if ((m = path.match(/^\/api\/jobs\/([\w-]+)\/approve$/))) {
    const j = find(m[1]);
    j.questions.forEach(q => { if (q.answer === null) q.answer = false; });
    j.status = "approved"; j.approved_at = now(); persist(); return j;
  }
  if ((m = path.match(/^\/api\/jobs\/([\w-]+)\/photos$/)) && method === "POST") {
    const j = find(m[1]); j.photos = j.photos || [];
    if (j.status === "approved") fail(400, "Already approved");
    if (DATA.meta.sites.find(x => x.site_id === j.site_id).photos_allowed === false) fail(403, "This customer doesn't allow photos. Say where the unit is in the note instead.");
    if (j.photos.length >= DATA.meta.max_photos_per_job) fail(400, `At most ${DATA.meta.max_photos_per_job} photos per job`);
    const pid = body.plant_id || j.plant_id, base = DATA.plants[pid] || fail(400, "Unknown unit on this site");
    const before = seenAt(pid), src = await thumb(body.image);
    const p = { photo_id: `${j.job_id}-P${j.photos.length + 1}-${Date.now() % 1e8}`, taken_at: now(), plant_id: pid, hint: "",
      analysis: { ...base, location: before ? before.analysis.location : base.location }, analysed_by: "demo", checks: [],
      moved_from: "", image_kept: !!src, _src: src };
    j.photos.push(p); persist();
    return { ...j, photo: p, last_location: before ? before.analysis.location : "", moved: false };
  }
  if ((m = path.match(/^\/api\/plants\/([\w-]+)\/record$/))) {
    const r = JSON.parse(JSON.stringify(DATA.records[m[1]] || fail(404, "Unit not found")));
    const mine = jobs().filter(j => j.plant_id === m[1] && j.status === "approved").map(j => ({
      job_id: j.job_id, date: j.approved_at.slice(0, 10), technician_name: j.technician_name, job_type_label: j.job_type_label,
      work_done: j.work_done, next_step: j.next_step, total_sek: j.total_sek }));
    r.entries = mine.concat(r.entries);
    r.memory = memoryOf(m[1]);
    return r;
  }
  fail(404, "Not found");
}
