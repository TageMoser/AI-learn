// The job engine for the one-file demo: a line-for-line port of the free path of
// the Python backend, so the demo reads any typed or spoken note, not only the
// samples. The server never uses this file; the server is the reference.
//   app/rules.py     extract(), classify(), hours, clock times, slang
//   app/pipeline.py  lines_from(), create_job(), answer(), add_more(), yes_no()
//   app/matching.py  similar_jobs(), candidate_questions()
//   app/photos.py    location_in()
// tests/test_engine_parity.py runs this file and the Python on every test note
// and fails if they disagree, so the two cannot drift apart.
// Needs ENGINE (data from scripts/build_static.py), defined before this file.
const Engine = (() => {
  const E = ENGINE, C = E.cfg;
  const PRICE = Object.fromEntries(E.items.map(p => [p.code, p]));
  const REFRIGERANTS = E.refrigerants;
  const rx = (s, f = "") => new RegExp(s, f);
  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const round = (x, d) => { const k = 10 ** d; return Math.round((x + Number.EPSILON) * k) / k; };

  // ------------------------------------------------------------ rules.py
  const NUM = {
    one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
    eleven: 11, twelve: 12, fifteen: 15, eighteen: 18, twenty: 20, thirty: 30,
    en: 1, ett: 1, "två": 2, tre: 3, fyra: 4, fem: 5, sex: 6, sju: 7, "åtta": 8, nio: 9,
    tio: 10, elva: 11, tolv: 12, femton: 15, arton: 18, tjugo: 20, trettio: 30,
  };
  const NUMW = Object.keys(NUM).join("|");
  const _NUMBER = `(\\d+(?:[.,]\\d+)?|${NUMW})`;
  const _HALF = String.raw`(\s+(?:and\s+a\s+half|och\s+(?:en|ett)\s+halv[t]?))?`;
  const _HOUR = String.raw`(?:hours|hour|hrs|timmar|timme|tim\b|h\b)`;
  const _num = tok => { tok = tok.toLowerCase(); return tok in NUM ? NUM[tok] : parseFloat(tok.replace(",", ".")); };

  function hours_in(sentence) {
    let s = sentence.toLowerCase();
    const fix = [...s.matchAll(/\bno wait\b|\bsorry\b|\bnej vänta\b|\bförlåt\b/g)];
    if (fix.length) {
      const last = fix[fix.length - 1], end = last.index + last[0].length;
      if (rx(`${_HOUR}|\\d|${NUMW}`).test(s.slice(end))) {
        let tail = s.slice(end);
        if (!rx(_HOUR).test(tail) && rx(_HOUR).test(s)) tail += " hours";
        s = tail;
      }
    }
    if (/half an hour|halvtimme|\ben\s+halv\s+timme\b/.test(s) && !/och en halv timme/.test(s)) return 0.5;
    if (/\ban hour and a half\b/.test(s)) return 1.5;
    const m = rx(`\\b${_NUMBER}${_HALF}\\s*${_HOUR}`).exec(s);
    if (m) return _num(m[1]) + (m[2] ? 0.5 : 0);
    if (C.PARSE_CLOCK) { const span = clock_span(s); if (span) return span; }
    return /\ban hour\b/.test(s) ? 1.0 : 0.0;
  }

  const _CLOCK_WORD = "(?:\\d{1,2}|" + Object.keys(NUM).filter(k => NUM[k] <= 12).join("|") + ")";
  const _TIME = rx(
    String.raw`\b(?:(\d{1,2})[:.](\d{2})(?!\d)` +
    `|(quarter past|quarter to|half|kvart över|kvart i|halv)\\s+(${_CLOCK_WORD})\\b` +
    `|(?:from|till|to|until|around|runt|dit|arrived|left|at|kl)\\s+(${_CLOCK_WORD})\\b(?!\\s*(?:bar|kilo|kg|hours|timm|liter|litre|percent|procent|grader|degrees)))`,
    "gi");
  const _SPAN_CUE = /\b(from|till|until|to|left|arrived|got there|från|kom dit|åkte|mellan|between)\b/i;
  function _clock(m) {
    if (m[1]) { const h = +m[1], mi = +m[2]; return h <= 23 && mi < 60 ? h + mi / 60 : null; }
    if (m[3]) {
      const word = m[3].toLowerCase(), n = m[4].toLowerCase(), h = /^\d+$/.test(n) ? +n : NUM[n];
      if (word === "quarter past" || word === "kvart över") return h + 0.25;
      if (word === "quarter to" || word === "kvart i") return h - 0.25;
      return word === "half" ? h + 0.5 : h - 0.5;
    }
    const n = m[5].toLowerCase(); return /^\d+$/.test(n) ? +n : NUM[n];
  }
  function clock_span(sentence) {
    if (!_SPAN_CUE.test(sentence)) return 0;
    const times = [...sentence.matchAll(_TIME)].map(_clock).filter(t => t !== null);
    if (times.length !== 2) return 0;
    let [a, b] = times;
    if (a < 6) a += 12;
    if (b <= a) b += 12;
    const d = b - a;
    return d > 0 && d <= 14 ? Math.min(Math.ceil(d * 2) / 2, 14) : 0;
  }
  function qty_before(sentence, unit_words) {
    const m = rx(`\\b${_NUMBER}${_HALF}\\s*(?:${unit_words})\\b`).exec(sentence.toLowerCase());
    return m ? _num(m[1]) + (m[2] ? 0.5 : 0) : null;
  }

  const _BROKEN = /dead|fail|seized|broke|haveri|skurit|sönder|trasig/;
  function classify(text) {
    const t = text.toLowerCase(), has = (...w) => w.some(x => t.includes(x));
    for (const clause of t.split(/[.!?]\s+/)) {
      const near = /(?:compressor|kompressor)\w*((?:\W+\w+){0,4})/.exec(clause);
      if (near && !/contactor|kontaktor/.test(clause) &&
        (_BROKEN.test(near[1]) || /(?:replac|new|swapped|changed|bytte|ny)\w*\W+(?:\w+\W+)?(?:the\W+)?(?:compressor|kompressor)/.test(clause)))
        return "compressor";
    }
    if (has("replaced the compressor", "new compressor", "compressor failure", "compressor had seized",
      "bytte kompressorn", "ny kompressor", "kompressorhaveri", "kompressorn hade skurit")) return "compressor";
    if (has("preventive", "annual service", "förebyggande", "årsservice")) return "preventive";
    if (has("leak search", "found a leak", "the leak", "leaking", "läcksök", "läckage", "läckan", "läcka ", "läckte")) return "leak_search";
    if (has("superheat", "poor cooling", "expansion valve", "överhettning", "kyleffekt", "expansionsventil")) return "exp_valve";
    if (has("fan motor", "evaporator fan", "fläktmotor", "förångarfläkt", "fläkten")) return "fan_motor";
    if (has("sensor", "defrost", "givare", "avfrostning")) return "sensor";
    return /alarm|larm|call[- ]?out|called out|utryckning|jour|trip|pressure|tryck|pressostat|reset|återställ|contactor|kontaktor|fault|fel(?![\p{L}\d_])|down(?![\p{L}\d_])|stopp|stood still|not running|wouldn't start|restart|omstart|error|breaker|fuse|säkring|panick|urgent|akut|emergency|tempera|warm|varm|thaw|iced|ice |frost|is /u.test(t) ? "alarm" : "other";
  }

  const _SLANG = {
    LSPR: [String.raw`snoop`, String.raw`bubble[- ]?test`, String.raw`soap spray`, String.raw`såpsprej`, String.raw`såpspray`, String.raw`bubbeltest`, String.raw`läcksökspray`],
    KVAV: [String.raw`\bn2\b`, String.raw`\bofn\b`, String.raw`\bnitro\b`, String.raw`kvävgas`, String.raw`kväve`],
    LOD: [String.raw`\btorch\b`, String.raw`hard[- ]?sold`, String.raw`hårdlöd`, String.raw`\blött\b`, String.raw`brazing rod`, String.raw`brännaren`],
    RENG: [String.raw`\bfoam`, String.raw`coil wash`, String.raw`skumm`],
    FILT: [String.raw`dr[iy]er core`, String.raw`\bdryer\b`, String.raw`torkkärna`, String.raw`\bny tork\b`, String.raw`\btorken\b`],
    TXV: [String.raw`\btev\b`, String.raw`\btx[- ]?valve`, String.raw`\btx-ventil`, String.raw`termostatiska`],
    EXV: [String.raw`\beev\b`, String.raw`\bakv\b`, String.raw`electronic valve`, String.raw`elektronisk ventil`],
    HPV: [String.raw`\bccmt\b`, String.raw`\bhp[- ]valve`, String.raw`\bhp-ventil`],
    FMOT: [String.raw`\bec[- ]motor`, String.raw`(?:swapped|replaced|changed|new)\s+(?:the\s+)?fan\b`, String.raw`bytte fläkten`, String.raw`\bny fläkt\b`],
    KOMP: [String.raw`(?:swapped|replaced|changed out|changed|new)\s+(?:the\s+)?(?:comp|compressor)\b`, String.raw`bytte kompen`, String.raw`bytte kompressorn`, String.raw`ny kompressor`],
    KONT: [String.raw`\bk1\b`, String.raw`\bk1:an\b`],
    PRESS: [String.raw`\b[hl]p[- ]switch`, String.raw`\b[hl]p-press`, String.raw`pressostat`],
    MAGV: [String.raw`coil on the .{0,25}valve`, String.raw`spolen på .{0,20}ventil`],
    TRG: [String.raw`pressure (?:sensor|transmitter)`, String.raw`trycksensor`, String.raw`tryckgivar`, String.raw`transmitter`],
    VXV: [String.raw`4-way`, String.raw`four-way`, String.raw`fyrvägs`],
    CIRK: [String.raw`grundfos`, String.raw`\bwilo\b`, String.raw`circ(?:ulation)? pump`, String.raw`cirk(?:ulations)?pump`],
    POE: [String.raw`emkarate`],
    GIV: [String.raw`\bprobes?\b`, String.raw`\bntc\b`, String.raw`proben`, String.raw`probarna`],
  };
  const _JOUR = /out[- ]of[- ]hours|night call|in the night|evening (?:job|call)|jourutryck|kvällsjobb|på natten|\bjour\b/;
  const _FILL_VERB = /topped up|charged|filled|put .{0,20}\bin\b|added|fyllde|laddade|påfyllning|hällde/;
  const _ASIDE = /other unit|worth a look|sounds (?:rough|bad)|need to order|almost empty|in the van|andra aggregatet|låter illa|värt att titta|måste beställa|nästan slut|i bilen/;
  const _NEGATED = ["no ", "not ", "without ", "didn't ", "inte ", "ingen ", "inget ", "utan "];
  const negatedBefore = (low, at) => { const pre = low.slice(0, at).slice(-25); return _NEGATED.some(n => pre.includes(n)); };

  function _slang_hits(low) {
    const out = new Map();
    for (const [code, pats] of Object.entries(_SLANG)) {
      for (const pat of pats) {
        const m = rx(pat).exec(low);
        if (m && !negatedBefore(low, m.index)) { out.set(code, 1); break; }
      }
    }
    if (out.has("TRG")) out.delete("GIV");
    return out;
  }

  const _NEXT_START = ["if ", "suggest", "recommend", "check ", "no remarks", "return visit", "follow",
    "om det", "föreslår", "återbesök", "håller den inte", "kommer larmet", "kolla ", "inga anmärkningar", "om isbildningen"];
  const _NEXT_ANY = ["should ", "needs to be planned", "bör "];
  const _DEPOT = ["depot", "waste oil", "scrap", "depå", "spillolj", "skrot"];
  const _REPLACED = /replac|new |fitted|installed|swapped|changed|put in|bytt|ny |nya |nytt |monter|satte i/;

  const _NOT_AFTER = ["left", "that", "so i", "and i", "replaced", "fitted", "installed", "checked", "swapped", "changed", "got", "in", "on", "at", "of", "with", "from", "to", "for", "and"].map(w => `(?<!\\b${w})`).join("");
  const _CLAUSE_START = rx(_NOT_AFTER + String.raw`\s+(?=(?:` + [
    String.raw`replaced (?!it\b)`, String.raw`fitted`, String.raw`installed`, String.raw`topped up`, String.raw`filled`, String.raw`pressure[- ]tested`, String.raw`re-?brazed`, String.raw`brazed`,
    String.raw`cleaned`, String.raw`washed`, String.raw`sprayed`, String.raw`used`, String.raw`went over`, String.raw`went through`, String.raw`found`, String.raw`on site for`, String.raw`it came to`,
    String.raw`it was`, String.raw`and then`, String.raw`then`, String.raw`left (?!around|at|about|\d)`, String.raw`got there`, String.raw`was there`, String.raw`took`, String.raw`put`, String.raw`charged`,
    String.raw`gave`, String.raw`swapped`, String.raw`changed`, String.raw`didn't`, String.raw`did not`, String.raw`no (?!remarks|wait)`, String.raw`eh`, String.raw`right`, String.raw`okay`, String.raw`check`,
    String.raw`next service`, String.raw`around`, String.raw`evening job`, String.raw`normal working`, String.raw`leak spray can`, String.raw`box temperature`,
    String.raw`(?:\d+(?:[.,]\d+)?|` + Object.keys(NUM).filter(k => k !== "en" && k !== "ett").join("|") + String.raw`)(?: and a half)? hours? of work`,
    String.raw`the \w+(?: \w+){0,6}? (?:is|was|sounds|had|has|looks|looked|are|were|should)`, String.raw`oil sample`,
    String.raw`dropped`, String.raw`adjusted`, String.raw`checked`, String.raw`reset`, String.raw`suggest`, String.raw`recommend`, String.raw`if`, String.raw`no remarks`, String.raw`return visit`,
    String.raw`bytte`, String.raw`satte`, String.raw`monterade`, String.raw`fyllde`, String.raw`tryckprovade`, String.raw`lödde`, String.raw`rengjorde`, String.raw`tvättade`, String.raw`sprejade`,
    String.raw`använde`, String.raw`gick över`, String.raw`hittade`, String.raw`var på plats`, String.raw`det blev`, String.raw`sen`, String.raw`lämnade`, String.raw`åkte`, String.raw`totalt`,
    String.raw`justerade`, String.raw`kontrollerade`, String.raw`återställde`, String.raw`föreslår`, String.raw`om`, String.raw`inga anmärkningar`, String.raw`återbesök`].join("|") + String.raw`)\b)`, "i");
  const _NEG_START = /\s+(?=(?:no (?!remarks|wait|\w+ (?:run|trip)\b)|didn't|did not|inte|ingen|inget)\b)/i;
  const strip = (s, chars) => { let a = 0, b = s.length; while (a < b && chars.includes(s[a])) a++; while (b > a && chars.includes(s[b - 1])) b--; return s.slice(a, b); };
  const pyStrip = s => s.replace(/^\s+|\s+$/g, "");

  function sentences_of(text) {
    text = pyStrip(text);
    let parts = text.split(/(?<=[.!?])\s+/).map(pyStrip).filter(Boolean);
    if (text.split(/\s+/).filter(Boolean).length > 20 * parts.length) {
      parts = parts.flatMap(p => p.split(_CLAUSE_START)).filter(c => strip(c, " ,")).map(c => strip(c, " ,"));
      parts = parts.flatMap(p => p.split(_NEG_START)).filter(c => strip(c, " ,")).map(c => strip(c, " ,"));
    }
    const out = [];
    for (const p of parts) {
      const low = p.toLowerCase();
      if (_DEPOT.some(w => low.includes(w)) && (low.match(rx(_HOUR, "g")) || []).length > 1)
        out.push(...p.split(/,\s+/).map(pyStrip).filter(Boolean));
      else out.push(p);
    }
    return out;
  }

  function extract(text) {
    const sentences = sentences_of(text);
    let labour = 0, depot = 0; const materials = new Map(), done = [], nxt = [];
    for (let s of sentences) {
      let low = s.toLowerCase(), h = hours_in(s);
      if (_NEXT_START.some(p => low.startsWith(p))) { nxt.push(s); continue; }
      const cuts = _NEXT_ANY.filter(c => low.includes(c)).map(c => low.indexOf(c));
      const cut = cuts.length ? Math.min(...cuts) : -1;
      if (cut >= 0) {
        nxt.push(s);
        s = pyStrip(s.slice(0, cut)); low = pyStrip(low.slice(0, cut));
        if (!s) continue;
        h = hours_in(s);
      }
      if (C.PARSE_ASIDES && _ASIDE.test(low)) {
        const parts = s.split(/,\s+(?:and then\s+|och sen\s+)?|\s+and then\s+|\s+och sen\s+/);
        const keep = parts.filter(c => !_ASIDE.test(c.toLowerCase()));
        nxt.push(...parts.filter(c => _ASIDE.test(c.toLowerCase())));
        s = pyStrip(keep.join(", ")); low = s.toLowerCase();
        if (!s) continue;
        h = hours_in(s);
      }
      if (_DEPOT.some(w => low.includes(w))) {
        if (C.PARSE_SLANG && /\bno depot|ingen depå|inte till depå/.test(low)) continue;
        depot = Math.max(depot, h || 0.5);
      } else if (h) labour = Math.max(labour, h);
      done.push(s);
      for (const item of E.items) {
        if (["labour", "travel", "depot", "fee"].includes(item.category)) continue;
        const hit = item.spoken.find(w => rx(`(?<!\\d)${esc(w)}`).test(low));
        if (hit === undefined) continue;
        if (negatedBefore(low, low.indexOf(hit))) continue;
        if (item.category === "part" && !_REPLACED.test(low)) continue;
        if (item.category === "part" && item.code === "GIV" && /pressure sens|trycksens|tryckgiv/.test(low)) continue;
        if (REFRIGERANTS.includes(item.code)) {
          const q = qty_before(s, C.PARSE_SLANG ? "kilos|kilo|kg|litres|liters|liter" : "kilos|kilo|kg");
          if (q === null) continue;
          materials.set(item.code, q);
        } else if (item.code === "POE") materials.set("POE", qty_before(s, "litres|liters|litre|liter|l") || 1);
        else if (item.code === "TXV" && materials.has("EXV")) continue;
        else if (item.code === "EXV") { materials.delete("TXV"); materials.set("EXV", 1); }
        else if (item.code === "GIV") materials.set("GIV", qty_before(s, "sensors|givare") || 1);
        else materials.set(item.code, 1);
      }
      if (C.PARSE_SLANG) {
        for (const [code, q] of _slang_hits(low)) {
          if (code === "POE") { if (!materials.has("POE")) materials.set("POE", qty_before(s, "litres|liters|litre|liter|l") || 1); continue; }
          if (code in PRICE && PRICE[code].category === "part" && !_REPLACED.test(low) && code !== "TRG") continue;
          if (code === "TRG" && !_REPLACED.test(low)) continue;
          if (code === "EXV") materials.delete("TXV");
          if (code === "TXV" && materials.has("EXV")) continue;
          if (!materials.has(code)) materials.set(code, q);
        }
        if (!materials.has("POE") && /\boil\b|olja/.test(low) && _FILL_VERB.test(low + " ") &&
          !/waste oil|spillolj|oil level|oljenivå|oil sample|oljeprov/.test(low))
          materials.set("POE", qty_before(s, "litres|liters|litre|liter|l") || 1);
        if (!REFRIGERANTS.some(c => materials.has(c)) && _FILL_VERB.test(low) && !_NEGATED.slice(0, 4).some(n => low.includes(n))) {
          const q = qty_before(s, "kilos|kilo|kg") || (/\bgas\b|refrigerant|köldmedi/.test(low) && qty_before(s, "litres|liters|liter"));
          if (q && !/\boil\b|olja|emkarate/.test(low)) materials.set("REF", q);
        }
        if (_JOUR.test(low)) materials.set("JOUR", 1);
      }
    }
    return {
      job_type: classify(text), work_done: done.join(" "), labour_hours: labour, depot_hours: depot,
      materials: [...materials].filter(([c]) => c in PRICE || c === "REF").map(([code, qty]) => ({ code, qty })),
      next_step: nxt.join(" "), location: "",
    };
  }

  // ------------------------------------------------------------ photos.py, location_in
  const _PLACE = rx(`\\b(${E.place_words})\\b`, "i");
  function location_in(text) {
    for (const sentence of (text || "").split(/(?<=[.;!?])\s+|\n/)) {
      if (!_PLACE.test(sentence)) continue;
      const parts = sentence.split(/,| and | but | och | men /).map(pyStrip).filter(Boolean);
      const hit = parts.find(p => _PLACE.test(p)) || pyStrip(sentence);
      return hit.replace(/[.;!? ]+$/, "").slice(0, 120);
    }
    return "";
  }

  // ------------------------------------------------------------ pipeline.py
  const line_amount = (code, qty) => round(PRICE[code].unit_price_sek * qty, 2);
  const mk_line = (code, qty, source, question_id = null) => {
    const it = PRICE[code];
    return { code, description: it.name, qty, unit: it.unit, unit_price_sek: it.unit_price_sek, amount_sek: line_amount(code, qty), source, question_id };
  };
  function lines_from(f, refrigerant) {
    const lines = [mk_line("ARB", f.labour_hours, "note"), mk_line("RESA", 1, "auto")];
    for (const m of f.materials) {
      let code = String(m.code || ""); const qty = Number(m.qty) || 1;
      if (code === "REF" && refrigerant) code = refrigerant;
      if (code === "JOUR" && qty > 0) lines.push(mk_line(code, 1, "note"));
      else if (code in PRICE && ["material", "refrigerant", "part"].includes(PRICE[code].category) && qty > 0) lines.push(mk_line(code, qty, "note"));
    }
    if (f.depot_hours > 0) lines.push(mk_line("DEPA", f.depot_hours, "note"), mk_line("MILJ", 1, "auto"));
    return lines;
  }
  function recalc(job) {
    job.total_sek = round(job.lines.reduce((s, l) => s + l.amount_sek, 0), 2);
    job.added_sek = round(job.lines.filter(l => l.source === "check_question").reduce((s, l) => s + l.amount_sek, 0), 2);
    const c = job.cost;
    c.stt_sek = round(c.stt_seconds / 60 * C.STT_EUR_PER_MIN * C.SEK_PER_EUR, 4);
    c.llm_sek = round((c.llm_input_tokens * C.LLM_EUR_PER_M_IN + c.llm_output_tokens * C.LLM_EUR_PER_M_OUT) / 1e6 * C.SEK_PER_EUR, 4);
    c.total_sek = round(c.stt_sek + c.llm_sek + c.vision_sek, 4);
    return job;
  }

  // ------------------------------------------------------------ matching.py
  const SKIP = new Set(["ARB", "RESA", "MILJ"]), VALVES = ["EXV", "TXV"];
  const _group = code => VALVES.includes(code) ? "VALVE" : REFRIGERANTS.includes(code) ? "REF" : code;
  const _groups = codes => new Set([...codes].filter(c => !SKIP.has(c)).map(_group));
  const learned = (jt, g, p) => {
    if (!C.LEARN_FROM_ANSWERS) return p;
    const [asked, yes] = E.answers[jt + "|" + g] || [0, 0], k = C.ANSWER_PRIOR;
    return (yes + k * p) / (asked + k);
  };
  const median = xs => { const s = [...xs].sort((a, b) => a - b), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };

  function similar_jobs(job) {
    const plant = E.plants[job.plant_id], site = E.sites[job.site_id];
    const mine = _groups(job.lines.map(l => l.code)), scored = [];
    for (const past of E.history) {
      if (past.job_type !== job.job_type) continue;
      const theirs = _groups(past.lines.map(l => l[0]));
      let both = 0; for (const g of mine) if (theirs.has(g)) both++;
      let score = 3.0 * (mine.size ? both / mine.size : 1.0);
      score += 1.0 * (past.plant_id === job.plant_id);
      score += 0.5 * (past.site_id === job.site_id);
      score += 1.0 * (E.sites[past.site_id].segment === site.segment);
      score += 0.3 * (E.plants[past.plant_id].refrigerant === plant.refrigerant);
      scored.push([score, past.date, past]);
    }
    scored.sort((a, b) => b[0] - a[0] || (a[1] < b[1] ? 1 : a[1] > b[1] ? -1 : 0));
    return scored.slice(0, C.SIMILAR_K).map(t => t[2]);
  }

  function candidate_questions(job) {
    const similar = similar_jobs(job);
    if (similar.length < 5) return [];
    const have = _groups(job.lines.map(l => l.code)), asked = new Set(job.questions.map(q => _group(q.code)));
    const plant = E.plants[job.plant_id];
    const stats = new Map();
    for (const past of similar) {
      const seen = new Set();
      for (const [code, qty, src] of past.lines) {
        const g = _group(code);
        if (SKIP.has(code) || seen.has(g)) continue;
        seen.add(g);
        if (!stats.has(g)) stats.set(g, []);
        stats.get(g).push([past, code, qty, src === "manager"]);
      }
    }
    const out = [];
    for (const [g, hits] of stats) {
      if (have.has(g) || asked.has(g)) continue;
      const n_with = hits.length, n_mgr = hits.filter(h => h[3]).length;
      let p_yes;
      if (!hits.length) p_yes = 0;
      else if (E.has_corrections) p_yes = (n_mgr + 1) / ((similar.length - n_with) + n_mgr + 3);
      else p_yes = n_with / similar.length;
      p_yes = learned(job.job_type, g, p_yes);
      if (p_yes < C.ASK_THRESHOLD) continue;
      let code, qtys;
      if (g === "REF") {
        code = plant.refrigerant;
        qtys = hits.filter(h => h[1] === code).map(h => h[2]);
        if (!qtys.length) qtys = hits.map(h => h[2]);
        if (!qtys.length) qtys = E.qtys[code] || [1.0];
      } else if (g === "VALVE") {
        let best = null, bestN = -1;
        for (const v of [...VALVES].sort()) { const n = hits.filter(h => h[1] === v).length; if (n > bestN) { best = v; bestN = n; } }
        code = best; qtys = [1.0];
      } else { code = g; qtys = hits.map(h => h[2]); if (!qtys.length) qtys = E.qtys[g] || [1.0]; }
      if (!(code in PRICE)) continue;
      const qty = median(qtys);
      const amount = line_amount(code, qty) + (code === "DEPA" ? PRICE.MILJ.unit_price_sek : 0);
      let ex = null;
      for (const h of hits) {
        const k = [h[0].site_id === job.site_id ? 1 : 0, h[0].date];
        if (!ex || k[0] > ex.k[0] || (k[0] === ex.k[0] && k[1] > ex.k[1])) ex = { k, p: h[0] };
      }
      const evidence = {
        similar_count: similar.length, with_item_count: n_with, manager_added_count: n_mgr,
        example_job_ids: hits.slice(0, 5).map(h => h[0].job_id),
        example_text: ex ? `${ex.p.job_id}, ${E.sites[ex.p.site_id].name}, ${ex.p.date}` : "Usually billed together with an item on this job",
        typical_qty: qty, typical_amount_sek: amount,
      };
      const text = E.question[g === "REF" ? g : code] || `Did you use: ${PRICE[code].name.toLowerCase()}?`;
      out.push([p_yes * amount, { question_id: "", code, text, evidence, answer: null, answered_via: null }]);
    }
    out.sort((a, b) => b[0] - a[0]);
    return out.map(t => t[1]);
  }

  function add_questions(job) {
    const room = C.MAX_QUESTIONS - job.questions.length;
    for (const q of candidate_questions(job).slice(0, Math.max(room, 0))) {
      q.question_id = `${job.job_id}-Q${job.questions.length + 1}`;
      job.questions.push(q);
    }
  }

  // ------------------------------------------------------------ the three steps a job goes through
  function create_job({ technician_id, site_id, plant_id, transcript, audio_seconds, job_id, created_at }) {
    const f = extract(transcript);
    const cost = { stt_seconds: audio_seconds, stt_sek: 0, llm_input_tokens: Math.floor(E.system_len / 3) + Math.floor(transcript.length / 3),
      llm_output_tokens: 60 + Math.floor(f.work_done.length / 3) + 15 * f.materials.length, llm_sek: 0, total_sek: 0,
      stt_model: C.STT_MODEL, llm_model: C.LLM_MODEL, vision_input_tokens: 0, vision_output_tokens: 0, vision_sek: 0, vision_model: "" };
    const job = { job_id, created_at, status: "questions", technician_id, site_id, plant_id, transcript, job_type: f.job_type,
      work_done: f.work_done || transcript, next_step: f.next_step, lines: lines_from(f, E.plants[plant_id] ? E.plants[plant_id].refrigerant : null),
      questions: [], cost, total_sek: 0, added_sek: 0, approved_at: null, exported_at: null, structured_by: "rules",
      location_said: f.location || location_in(transcript), photos: [] };
    add_questions(job);
    suggest(job, f);
    if (!job.questions.length) job.status = "review";
    return recalc(job);
  }
  // Follow-ups for a note that fits no known job type: rules of thumb (rules.py, suggest; pipeline.py, add_suggested)
  const HINTS = [[/\bvent\b|ventilation|\bfans?\b|fläkt/, ["FMOT", "KONT"]], [/leak|läck/, ["LSPR", "KVAV"]],
    [/valve|ventil(?![\p{L}\d_])|ventilen/u, ["LOD", "KVAV", "FILT"]], [/compressor|kompressor/, ["POE", "FILT", "KONT"]],
    [/clean|wash|rengj|tvätt/, ["RENG"]], [/sensor|givare|probe/, ["GIV"]]];
  function suggest(job, f) {
    job.clarify = "";
    if (f.job_type !== "other") return;
    const low = job.transcript.toLowerCase(), codes = [];
    for (const [pat, cs] of HINTS) if (pat.test(low)) for (const c of cs) if (!codes.includes(c)) codes.push(c);
    const have = _groups(job.lines.map(l => l.code)), asked = new Set(job.questions.map(q => _group(q.code)));
    let room = C.MAX_QUESTIONS - job.questions.filter(q => q.answer === null).length;
    for (const code of codes.slice(0, 4)) {
      const g = _group(code);
      if (room <= 0) break;
      if (have.has(g) || asked.has(g)) continue;
      const qty = median(E.qtys[code] || [1.0]);
      job.questions.push({ question_id: `${job.job_id}-Q${job.questions.length + 1}`, code,
        text: E.question[code] || `Did you use: ${PRICE[code].name.toLowerCase()}?`,
        evidence: { similar_count: 0, with_item_count: 0, manager_added_count: 0, example_job_ids: [],
          example_text: "Usually needed for this kind of work", typical_qty: qty, typical_amount_sek: line_amount(code, qty) },
        answer: null, answered_via: null });
      asked.add(g); room--;
    }
    if (!f.materials.length) job.clarify = "Which parts or materials did you use? Name them and I'll add them.";
  }
  function answer(job, question_id, yes, via) {
    const q = job.questions.find(q => q.question_id === question_id);
    if (q.answer !== null) job.lines = job.lines.filter(l => l.question_id !== question_id);
    q.answer = yes; q.answered_via = via;
    if (yes) {
      job.lines.push(mk_line(q.code, q.evidence.typical_qty, "check_question", question_id));
      if (q.code === "DEPA") job.lines.push(mk_line("MILJ", 1, "check_question", question_id));
      add_questions(job);
    }
    if (job.questions.every(q => q.answer !== null)) job.status = "review";
    return recalc(job);
  }
  function add_more(job, text, audio_seconds) {
    const f = extract(text);
    job.cost.llm_input_tokens += Math.floor(E.system_len / 3) + Math.floor(text.length / 3);
    job.cost.llm_output_tokens += 60 + 15 * f.materials.length;
    const have = new Set(job.lines.map(l => l.code));
    const fresh = lines_from(f, E.plants[job.plant_id] ? E.plants[job.plant_id].refrigerant : null).filter(l => !have.has(l.code) && l.code !== "ARB" && l.code !== "RESA");
    job.lines.push(...fresh);
    // the note gave no time and this one does: fill in the labour line (pipeline.py, add_more)
    const at = job.lines.findIndex(l => l.code === "ARB");
    if (at >= 0 && job.lines[at].qty === 0 && f.labour_hours > 0) { job.lines[at] = mk_line("ARB", f.labour_hours, "note"); fresh.unshift(job.lines[at]); }
    job.transcript = `${job.transcript} ${text}`.trim();
    job.location_said = f.location || location_in(text) || job.location_said;
    job.cost.stt_seconds += audio_seconds;
    recalc(job);
    return fresh;
  }
  // service.py, _check_is_a_note: "hello" is not a work order
  function is_note(text) {
    const f = extract(text);
    if (!(f.labour_hours || f.depot_hours) && /^(why|what|how come|who|which|are you|do you|did you|should i|varför|vad|vem|vilken|ska jag)(?![\p{L}])|\?$/iu.test(text.trim())) return false;
    return !!(f.labour_hours || f.depot_hours || f.materials.length) || (text.toLowerCase().match(/[a-zåäö]+/g) || []).length >= 8;
  }
  return { extract, classify, hours_in, location_in, create_job, answer, add_more, is_note, similar_jobs, candidate_questions };
})();
if (typeof module !== "undefined") module.exports = { Engine };
