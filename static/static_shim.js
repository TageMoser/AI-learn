// Replaces api() in the static, server-less build (see scripts/build_static.py).
// Jobs are made by Engine (static/engine.js), the port of the backend's free
// path, and kept in this browser. Everything else is data the build embedded.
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
// what service._view adds: the names a screen needs
function view(j) {
  const site = DATA.meta.sites.find(s => s.site_id === j.site_id), plant = site.plants.find(p => p.plant_id === j.plant_id);
  return Object.assign(j, { site_name: site.name, customer: site.customer, plant_name: plant.name,
    technician_name: DATA.meta.technicians.find(t => t.technician_id === j.technician_id).name,
    job_type_label: ENGINE.labels[j.job_type], mock: true, photos_allowed: site.photos_allowed !== false });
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

// Personal logins, as the server does them with Supabase Auth (app/auth.py,
// LOGINS.md), kept in this browser. The demo accounts' password is "demo"; a
// person an admin adds gets a one-time password and chooses their own.
const PEOPLEKEY = "wo-demo-people-v1", SESSIONKEY = "wo-demo-session-v1";
const ascii = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
function seedPeople() {
  return [{ name: "Karin Lund", role: "admin" }, ...DATA.meta.technicians.map(t => ({ name: t.name, role: "technician" }))]
    .map((p, i) => ({ user_id: "u-" + (i + 1), email: ascii(p.name).replace(/\s+/g, ".") + "@norrkyl.se", name: p.name, role: p.role,
      company_id: "Norrkyl AB", must_change_password: false, password: "demo" }));
}
let PEOPLE_;
function people() { if (!PEOPLE_) { try { PEOPLE_ = JSON.parse(localStorage.getItem(PEOPLEKEY)); } catch (e) { } if (!Array.isArray(PEOPLE_)) PEOPLE_ = seedPeople(); } return PEOPLE_; }
function savePeople() { try { localStorage.setItem(PEOPLEKEY, JSON.stringify(PEOPLE_)); } catch (e) { } }
let SESSION_MEM = null;                                     // when storage is blocked: this page view only
function session() { let id = SESSION_MEM; try { id = localStorage.getItem(SESSIONKEY) || id; } catch (e) { } return people().find(p => p.user_id === id) || null; }
function setSession(p) { SESSION_MEM = p ? p.user_id : null; try { p ? localStorage.setItem(SESSIONKEY, p.user_id) : localStorage.removeItem(SESSIONKEY); } catch (e) { } }
const pub = p => ({ email: p.email, name: p.name, company: p.company_id, company_name: p.company_id, role: p.role, must_change_password: p.must_change_password });
const member = p => ({ user_id: p.user_id, company_id: p.company_id, email: p.email, name: p.name, role: p.role, must_change_password: p.must_change_password });
function otp() { const a = "abcdefghjkmnpqrstuvwxyz23456789"; return [0, 1, 2].map(() => Array.from({ length: 4 }, () => a[Math.floor(Math.random() * a.length)]).join("")).join("-"); }
const RANK = { technician: 0, manager: 1, admin: 2 };
function authApi(path, method, body) {
  let m;
  const me = session();
  if (path === "/api/auth/me") return { signed_in: !!me, ...(me ? pub(me) : {}), logins: true,
    demo_accounts: people().filter(p => p.password === "demo").map(p => ({ email: p.email, name: p.name, role: p.role })) };
  if (path === "/api/auth/login") {
    const p = people().find(p => p.email === String(body.email || "").trim().toLowerCase());
    if (!p || p.password !== body.password) fail(401, "Wrong email or password");
    setSession(p); return pub(p);
  }
  if (path === "/api/auth/logout") { setSession(null); return { ok: true }; }
  if (path === "/api/auth/password") {
    if (!me) fail(401, "Sign in first");
    if (String(body.password || "").length < 10) fail(400, "Use at least 10 characters");
    me.password = body.password; me.must_change_password = false; savePeople(); return { ok: true };
  }
  if (!me) fail(401, "Sign in first");
  if (RANK[me.role] < 2) fail(403, "Only an admin can do this.");
  const own = id => people().find(p => p.user_id === id) || fail(404, "No such person");
  if (path === "/api/people" && method === "GET") return people().map(member);
  if (path === "/api/people" && method === "POST") {
    const email = String(body.email || "").trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) fail(400, "Not an email address");
    if (people().some(p => p.email === email)) fail(409, "That email already has a login");
    const pw = otp(), p = { user_id: "u-" + Date.now(), email, name: (body.name || email.split("@")[0]).trim().slice(0, 100), role: body.role,
      company_id: me.company_id, must_change_password: true, password: pw };
    people().push(p); savePeople(); return { ...pub(p), user_id: p.user_id, one_time_password: pw };
  }
  if ((m = path.match(/^\/api\/people\/([\w-]+)\/reset-password$/))) {
    const p = own(m[1]), pw = otp(); p.password = pw; p.must_change_password = true; savePeople(); return { one_time_password: pw };
  }
  if ((m = path.match(/^\/api\/people\/([\w-]+)$/)) && method === "PUT") {
    const p = own(m[1]);
    if (!(body.role in RANK)) fail(400, "Unknown role");
    if (p === me && body.role !== "admin") fail(400, "You can't remove your own admin role");
    p.role = body.role; savePeople(); return member(p);
  }
  if ((m = path.match(/^\/api\/people\/([\w-]+)$/)) && method === "DELETE") {
    const p = own(m[1]); if (p === me) fail(400, "You can't remove yourself");
    PEOPLE_ = people().filter(x => x !== p); savePeople(); return { ok: true };
  }
  fail(404, "Not found");
}

// Settings > Price list. The demo's own list, and the price import (PRICES.md)
// with the two sample files: their report is what the server made from them.
const BOOKKEY = "wo-demo-book-v1";
let BOOK = null; try { BOOK = JSON.parse(localStorage.getItem(BOOKKEY)); } catch (e) { }
function bookSummary() {
  if (BOOK) return BOOK.summary;
  return { source: "synthetic", imported_at: "", articles: DATA.meta.price_list.length, with_list_price: DATA.meta.price_list.length, past_invoice_lines: 0, customers: 0 };
}
DATA.meta.price_book = bookSummary();
DATA.meta.sample_files = { prices: DATA.price_demo.prices_csv, invoices: DATA.price_demo.invoices_csv };
function priceSearch(q) {
  const t = ascii(q);
  const list = BOOK ? DATA.price_demo.articles.map(a => ({ code: a.article_no, article_no: a.article_no, name: a.name, unit: a.unit, category: a.category, unit_price_sek: a.unit_price_sek }))
                    : DATA.meta.price_list.map(p => ({ ...p, article_no: "", spoken: ((ENGINE.items.find(i => i.code === p.code) || {}).spoken || []).join(" ") }));
  return list.filter(a => ascii(`${a.code} ${a.article_no} ${a.name} ${a.category} ${a.spoken || ""}`).includes(t)).map(({ spoken, ...a }) => a)
    .map(a => ({ ...a, score: null, price_source: a.unit_price_sek == null ? "history" : "list", price_note: "" }));
}
function priceImport(fd) {
  const names = [...fd.getAll("prices"), ...fd.getAll("invoices")].map(f => f.name);
  const sample = ["prislista_exempel.csv", "fakturarader_exempel.csv"];
  if (!names.length) fail(400, "Choose a price list or invoice file");
  if (names.some(n => !sample.includes(n))) fail(400, "This demo has no server to read your own files. Try the sample files; with the server, your Excel or CSV files are read the same way.");
  const report = JSON.parse(JSON.stringify(DATA.price_demo.report));
  if (fd.get("dry_run") === "true") return { saved: false, report };
  report.summary.imported_at = now();
  BOOK = { summary: report.summary }; try { localStorage.setItem(BOOKKEY, JSON.stringify(BOOK)); } catch (e) { }
  DATA.meta.price_book = report.summary;
  return { saved: true, report };
}

async function api(path, opts = {}) {
  const method = opts.method || "GET";
  const body = opts.json || (opts.body instanceof FormData ? Object.fromEntries(opts.body.entries()) : {});
  let m;
  if (path.startsWith("/api/auth/") || path.startsWith("/api/people")) {
    try { return authApi(path, method, body); }
    catch (e) { if (e.status === 401 && !path.startsWith("/api/auth/")) { setWho(null); go("signin"); } throw e; }
  }
  if (path.startsWith("/api/prices/import")) return priceImport(opts.body);
  if (path.startsWith("/api/prices")) { const u = new URL(path, "http://x"); return { summary: bookSummary(), matches: u.searchParams.get("q") ? priceSearch(u.searchParams.get("q")) : [] }; }
  if (path === "/api/meta") return DATA.meta;
  if (path === "/api/catchrate") return DATA.catchrate;
  if (path === "/api/manager/jobs") return [...jobs()].sort((a, b) => b.created_at.localeCompare(a.created_at));
  if (path === "/api/demo/reset") {
    JOBSTORE = JSON.parse(JSON.stringify(DATA.seed)); persist();
    SITEPOL = {}; try { localStorage.removeItem(SITEKEY); localStorage.removeItem(BOOKKEY); } catch (e) { }
    BOOK = null; DATA.meta.price_book = bookSummary();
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
    const text = String(body.text || "").trim();
    if (!text) fail(400, "No note yet: say, type or pick a sample");
    if (!DATA.meta.technicians.some(t => t.technician_id === body.technician_id) || !DATA.plants[body.plant_id]) fail(400, "Unknown technician, site or unit");
    if (!Engine.is_note(text)) fail(400, "No job found in that note. Say what you did, what you used and how long it took.");
    const id = "N-" + (1 + Math.max(1000, ...jobs().map(j => +j.job_id.split("-")[1] || 0)));
    const secs = +body.duration_seconds || Math.round((text.split(/\s+/).length / 2.3 + 2) * 10) / 10;
    const j = view(Engine.create_job({ technician_id: body.technician_id, site_id: body.site_id, plant_id: body.plant_id,
      transcript: text, audio_seconds: secs, job_id: id, created_at: now() }));
    jobs().push(j); persist(); return j;
  }
  if ((m = path.match(/^\/api\/jobs\/([\w-]+)\/questions\/([\w-]+)\/answer$/))) {
    const j = find(m[1]);
    if (j.status === "approved" || !j.questions.some(q => q.question_id === m[2])) fail(400, "This question can't be answered");
    Engine.answer(j, m[2], !!body.yes, "tap"); persist(); return view(j);
  }
  if ((m = path.match(/^\/api\/jobs\/([\w-]+)\/more$/))) {
    const j = find(m[1]), text = String(body.text || "").trim();
    if (j.status === "approved") fail(400, "Already approved");
    if (!text) fail(400, "Nothing to add");
    const added = Engine.add_more(j, text, Math.round((text.split(/\s+/).length / 2.3 + 1) * 10) / 10);
    persist(); return { ...view(j), heard: text, added_lines: added };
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
