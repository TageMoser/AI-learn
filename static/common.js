// Small helpers shared by the three screens. No framework, no build step.
const $ = (sel, el = document) => el.querySelector(sel);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const kr = n => Math.round(n).toLocaleString("sv-SE") + " kr";
const ore = n => n < 1 ? (n * 100).toLocaleString("sv-SE", { maximumFractionDigits: 1 }) + " öre" : n.toLocaleString("sv-SE", { maximumFractionDigits: 2 }) + " kr";
const num = n => Number(n).toLocaleString("sv-SE", { maximumFractionDigits: 2 });

async function api(path, opts = {}) {
  if (opts.json) { opts.body = JSON.stringify(opts.json); opts.headers = { "Content-Type": "application/json" }; }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || "Något gick fel (" + r.status + ")");
  return data;
}

const SOURCE_TAG = {
  check_question: '<span class="tag add">Tillagd via kontrollfråga</span>',
  manager: '<span class="tag mgr">Ändrad av arbetsledare</span>',
  auto: '<span class="tag auto">Automatisk</span>',
};
const STATUS_SV = { questions: "Väntar på tekniker", review: "Att granska", approved: "Godkänd" };

function linesTable(job) {
  const rows = job.lines.map(l => `<tr class="${l.source === "check_question" ? "added" : l.source === "manager" ? "mgr" : ""}">
    <td>${esc(l.description)}${SOURCE_TAG[l.source] || ""}</td>
    <td class="n">${num(l.qty)} ${esc(l.unit)}</td><td class="n">${kr(l.amount_sek)}</td></tr>`).join("");
  return `<table><thead><tr><th>Rad</th><th class="n">Antal</th><th class="n">Belopp</th></tr></thead><tbody>${rows}</tbody></table>
    <div class="total"><span>Summa exkl. moms</span><span>${kr(job.total_sek)}</span></div>
    ${job.added_sek > 0 ? `<div class="plus">varav ${kr(job.added_sek)} tillagt via kontrollfrågor</div>` : ""}`;
}

function costLine(job) {
  const c = job.cost;
  return `AI-kostnad för jobbet: <b>${ore(c.total_sek)}</b> (tal till text ${Math.round(c.stt_seconds)} s: ${ore(c.stt_sek)}, språkmodell: ${ore(c.llm_sek)})${job.mock ? ". Uppskattad, demoläge." : ""}`;
}

function whyText(q) {
  const e = q.evidence;
  let s = `Fanns med på ${e.with_item_count} av ${e.similar_count} liknande jobb`;
  if (e.manager_added_count) s += `, och arbetsledaren fick lägga till det i efterhand på ${e.manager_added_count}`;
  return s + `. Exempel: ${e.example_text_sv}.`;
}
