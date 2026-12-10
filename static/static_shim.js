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

async function api(path, opts = {}) {
  const method = opts.method || "GET";
  const body = opts.json || (opts.body instanceof FormData ? Object.fromEntries(opts.body.entries()) : {});
  let m;
  if (path === "/api/meta") return DATA.meta;
  if (path === "/api/catchrate") return DATA.catchrate;
  if (path === "/api/manager/jobs") return [...jobs()].sort((a, b) => b.created_at.localeCompare(a.created_at));
  if (path === "/api/demo/reset") { JOBSTORE = JSON.parse(JSON.stringify(DATA.seed)); persist(); return { ok: true }; }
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
  if ((m = path.match(/^\/api\/plants\/([\w-]+)\/record$/))) {
    const r = JSON.parse(JSON.stringify(DATA.records[m[1]] || fail(404, "Unit not found")));
    const mine = jobs().filter(j => j.plant_id === m[1] && j.status === "approved").map(j => ({
      job_id: j.job_id, date: j.approved_at.slice(0, 10), technician_name: j.technician_name, job_type_label: j.job_type_label,
      work_done: j.work_done, next_step: j.next_step, total_sek: j.total_sek }));
    r.entries = mine.concat(r.entries); return r;
  }
  fail(404, "Not found");
}
