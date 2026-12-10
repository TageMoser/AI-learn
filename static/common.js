// Small helpers shared by the three screens. No framework, no build step.
const $ = (sel, el = document) => el.querySelector(sel);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const kr = n => Math.round(n).toLocaleString("en-US") + " kr";
const num = n => Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
const cost = n => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 3 }) + " kr";

async function api(path, opts = {}) {
  if (opts.json) { opts.body = JSON.stringify(opts.json); opts.headers = { "Content-Type": "application/json" }; }
  let r;
  try { r = await fetch(path, opts); }
  catch (e) { const err = new Error("No connection. Check your signal and try again."); err.status = 0; throw err; }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { const err = new Error(data.detail || "Something went wrong (" + r.status + ")"); err.status = r.status; throw err; }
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
  try { await t.updateCallbackDone; } catch (e) { }
  t.finished.catch(() => { }).then(() => { if (out instanceof Element) out.style.viewTransitionName = ""; });
  return out;
}

const CHECK = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
const STATUS = { questions: "With engineer", review: "To review", approved: "Approved" };
const why = q => `On ${q.evidence.with_item_count} of ${q.evidence.similar_count} similar jobs`;
