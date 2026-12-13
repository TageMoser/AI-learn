// Small helpers shared by the three screens. No framework, no build step.
const $ = (sel, el = document) => el.querySelector(sel);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const kr = n => Math.round(n).toLocaleString("en-US") + " kr";
const num = n => Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
// One date style everywhere: "12 Dec", with the year only when it is not this year.
const shortDay = iso => { if (!iso) return ""; const d = new Date(iso.length === 10 ? iso + "T12:00" : iso); if (isNaN(d)) return String(iso);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(d.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}) }); };
const cost = n => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 3 }) + " kr";

async function api(path, opts = {}) {
  if (opts.json) { opts.body = JSON.stringify(opts.json); opts.headers = { "Content-Type": "application/json" }; }
  let r;
  try { r = await fetch(path, opts); }
  catch (e) { const err = new Error("No connection. Check your signal and try again."); err.status = 0; throw err; }
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && !path.startsWith("/api/auth/")) { setWho(null); go("signin"); }     // signed out elsewhere, or removed
  if (!r.ok) {
    // detail is a sentence from the server; anything else (a 422 list, a host's own error page) gets one here
    const said = typeof data.detail === "string" ? data.detail : "";
    const msg = said || (r.status === 413 ? "That file is too large to send."
      : r.status >= 502 ? "The server took too long to answer. Nothing was lost: try again."
      : r.status === 422 ? "Something in that was missing or not valid. Check it and try again."
      : "That didn't go through. Try again.");
    const err = new Error(msg); err.status = r.status; throw err;
  }
  return data;
}

// Animate one step into the next. The tapped element (if any) morphs into
// whatever update() returns; everything else cross-fades. Browsers without
// view transitions just run update().
async function morph(from, update) {
  const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!document.startViewTransition || calm) return update();
  let out;
  if (from) from.style.viewTransitionName = "pick";
  const t = document.startViewTransition(() => {
    if (from) from.style.viewTransitionName = "";
    out = update();
    if (from && out instanceof Element) out.style.viewTransitionName = "pick";
  });
  t.ready.catch(() => { });                     // leaving the page mid-animation aborts it: harmless
  try { await t.updateCallbackDone; } catch (e) { }
  t.finished.catch(() => { }).then(() => { if (out instanceof Element) out.style.viewTransitionName = ""; });
  return out;
}

const CHECK = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
const STATUS = { questions: "With engineer", review: "To review", approved: "Approved" };
const why = q => q.evidence.similar_count ? `On ${q.evidence.with_item_count} of ${q.evidence.similar_count} similar jobs` : q.evidence.example_text;

// ---- who is signed in, and the header for each screen.
// Two ways in. With personal logins (a server on Supabase Auth, LOGINS.md) the
// server knows who is signed in: email and password, a role per company. Without
// them (a server with no logins set up) sign-in is a choice of name on this
// device. Either way the screens only ever read signedIn(): this device keeps a
// copy, so a screen draws at once, and checks it with the server in the background.
const STATIC_BUILD = typeof DATA !== "undefined";            // the one-file demo routes on #hash
const ROUTES = { signin: "/signin", tech: "/", my: "/my", manager: "/manager", sites: "/sites", billing: "/billing", catchrate: "/catchrate", people: "/people", settings: "/settings" };
const NAV = {
  engineer: [["tech", "New job"], ["my", "My jobs"]],
  manager: [["manager", "Review"], ["sites", "Sites"], ["billing", "Billing"], ["catchrate", "Results"], ["settings", "Settings"]],
};
const HOME = { engineer: "tech", manager: "manager" };
const ROLE_NAME = { technician: "Engineer", manager: "Manager", admin: "Admin" };
// an admin is a manager who also manages people
const navOf = w => w.admin ? [...NAV.manager.slice(0, -1), ["people", "People"], ...NAV.manager.slice(-1)] : NAV[w.role];
const WHO = "wo-who";
const link = p => STATIC_BUILD ? "#" + p : ROUTES[p];
function who() { try { const w = JSON.parse(localStorage.getItem(WHO)); return w && NAV[w.role] ? w : null; } catch (e) { return null; } }
function setWho(w) { try { w ? localStorage.setItem(WHO, JSON.stringify(w)) : localStorage.removeItem(WHO); } catch (e) { } MEMO = w; }
let MEMO;                                                     // when storage is blocked, remember for this page view
const signedIn = () => who() || MEMO || null;
// The server's account (/api/auth/me) as this device's copy. tech: which
// engineer on the job sheets this login is (engineers only).
const fromLogin = (m, tech) => ({ role: m.role === "technician" ? "engineer" : "manager", admin: m.role === "admin",
  id: m.role === "technician" ? tech : "office", name: m.name || m.email, email: m.email, company: m.company_name || m.company, login: true });
let MEP;
const account = (fresh) => (!fresh && MEP) || (MEP = api("/api/auth/me").catch(() => ({ logins: false, signed_in: false })));
async function signOut() {
  const w = signedIn();
  if (w && w.login) await api("/api/auth/logout", { method: "POST" }).catch(() => { });
  MEP = null; setWho(null); go("signin");
}
// The copy on this device must match the server: signed out, removed, or a new role.
function verify() {
  const w = signedIn();
  account(true).then(m => {
    if (!m.logins) { if (w && w.login) { setWho(null); go("signin"); } return; }
    if (!m.signed_in || m.must_change_password || !w || w.email !== m.email) { setWho(null); go("signin"); return; }
    const now = fromLogin(m, w.id);
    if (now.role !== w.role || now.admin !== !!w.admin || now.name !== w.name) { setWho(now); if (STATIC_BUILD) go(HOME[now.role]); else location.reload(); }
  });
}
// "Demo" without an AI key, "Live" with one. The one-file demo has its own badge.
let METAP;
function badge() {
  const el = document.querySelector("header.top #mode");
  if (!el || STATIC_BUILD || el.textContent) return;
  (METAP = METAP || api("/api/meta")).then(m => { el.textContent = m.mock ? "Demo" : "Live"; }).catch(() => { });
}
function go(p) { if (STATIC_BUILD) location.hash = p; else location.href = ROUTES[p]; }
// Draws the header for this screen. Returns who is signed in, or null when the
// screen is not theirs: then it has already sent them where they belong.
function shell(page) {
  const w = signedIn();
  if (page !== "signin" && (!w || !navOf(w).some(([p]) => p === page))) { go(w ? HOME[w.role] : "signin"); return null; }
  const nav = document.querySelector("header.top nav"), mine = document.querySelector("header.top .me");
  if (nav) nav.innerHTML = w && page !== "signin" ? navOf(w).map(([p, l]) => `<a href="${link(p)}" data-p="${p}"${p === page ? ' class="on" aria-current="page"' : ""}>${l}</a>`).join("") : "";
  badge();
  if (mine) {
    mine.innerHTML = w && page !== "signin" ? `<span title="${esc(w.email || "")}">${esc(w.name)}</span><a href="${link("signin")}" id="signout">Sign out</a>` : "";
    const out = mine.querySelector("#signout"); if (out) out.onclick = e => { e.preventDefault(); signOut(); };
  }
  if (w && page !== "signin") verify();
  return w;
}
