"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
// Conversa própria de cada aba (o motor Claude guarda histórico por conversa).
const CONV = sessionStorage.getItem("shanti-conv") || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
sessionStorage.setItem("shanti-conv", CONV);
// Token do servidor (SHANTI_TOKEN): pedido uma vez quando um POST volta 401 e guardado neste navegador.
const api = async (path, body, retried) => {
  const headers = {"Content-Type": "application/json"};
  const tok = localStorage.getItem("shanti-token");
  if (body && tok) headers["X-Shanti-Token"] = tok;
  const r = await fetch(path, body ? {method: "POST", headers, body: JSON.stringify(body)} : {});
  if (r.status === 401 && body && !retried) {
    const t = prompt("Token do Shanti OS (SHANTI_TOKEN)");
    if (t) { localStorage.setItem("shanti-token", t); return api(path, body, true); }
  }
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.status);
  return j;
};

// Markdown mínimo e seguro: escapa tudo e depois aplica código, negrito, tabelas e listas.
function md(text) {
  const blocks = String(text).split(/```(?:json)?\n?/);
  return blocks.map((b, i) => i % 2 ? `<pre>${esc(b)}</pre>` : mdInline(b)).join("");
}
function mdInline(t) {
  const lines = esc(t).split("\n"), out = [];
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (l.trim().startsWith("|") && lines[i+1] && /^\s*\|[-| ]+\|\s*$/.test(lines[i+1])) {
      const row = x => x.trim().replace(/^\||\|$/g, "").split("|").map(c => fmt(c.trim()));
      let h = `<table><tr>${row(l).map(c => `<th>${c}</th>`).join("")}</tr>`; i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) { h += `<tr>${row(lines[i]).map(c => `<td>${c}</td>`).join("")}</tr>`; i++; }
      out.push(h + "</table>"); i--; continue;
    }
    if (/^\s*- /.test(l)) { out.push(`<div>• ${fmt(l.replace(/^\s*- /, ""))}</div>`); continue; }
    out.push(l ? `<div>${fmt(l)}</div>` : "<br>");
  }
  return out.join("");
}
const fmt = s => s.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");

// abas
document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  document.querySelectorAll("nav button, .tab").forEach(x => x.classList.remove("on"));
  b.classList.add("on"); $("#" + b.dataset.tab).classList.add("on");
  ({grafo: loadGraph, processos: loadProcs, diario: loadJournal})[b.dataset.tab]?.();
});

let STATE = null;
async function loadPanel() {
  const s = STATE = await api("/api/estado");
  const sm = s.summary, env = s.kernel_environment;
  $("#commit").textContent = `M-Core ${(s.source.commit || "?").slice(0, 10)} · ${s.source.branch || ""}`;
  const fr = sm.FINAL_ROOT;
  $("#root").innerHTML = `<div class="big">FINAL_ROOT <span class="state ${esc(fr.state)}">${esc(fr.state)}</span></div>
    <div><code>Nonempty (FINAL_ROOT S)</code> — ${fr.state === "CLOSED_MATH" ? "certificado " + esc(fr.certificate_sha256) : esc(fr.text)}</div>
    <div class="small muted">Tipo <code>${esc(fr.lean.type)}</code> · exatidão <code>${esc(fr.lean.exactness)}</code> · portão CLOSED_MATH ${esc(s.closed_math_gate_state)}</div>
    <div>UNIVERSAL_GREEN = ${sm.UNIVERSAL_GREEN} · linhas fechadas pelo juiz ${esc(sm.LINES_GREEN)} · pontes no kernel (registro) ${esc(sm.BRIDGES_IN_KERNEL)} · produtores abertos ${esc(sm.PRODUCERS_OPEN)} · ligações abertas ${esc(sm.LINKINGS_OPEN)}</div>
    <div class="muted small">Kernel Lean aqui: ${env.lake ? "disponível" : "indisponível"} · saída de compilação: ${env.file_status ? "presente" : "ausente"} · hash da avaliação ${esc(s.output_sha256.slice(0, 12))}</div>`;
  $("#lines").innerHTML = s.lines.map(l => {
    const pcs = [...l.bridges, ...l.obligations, ...(l.linking ? [l.linking] : [])].map(p => {
      return `<span class="piece ${esc(p.state)}" title="${esc(p.state)} · registro: ${esc(p.status)}">${esc(p.id)}</span>`;
    }).join("");
    return `<div class="card" data-line="${esc(l.id)}"><div><b>${esc(l.problem)}</b> <span class="state ${esc(l.final_state)}">${esc(l.final_state)}</span></div>
      <div class="small"><code>${esc(l.statement)}</code></div><div class="muted small">${esc(l.final_state_reason)}</div><div class="pieces">${pcs}</div></div>`;
  }).join("");
  document.querySelectorAll(".card").forEach(c => c.onclick = () => { askText(`rota ${c.dataset.line}`); $('nav button[data-tab="conversa"]').click(); });
  const ax = await api("/api/eixos");
  const seg = (w, cls, t) => `<i class="${cls}" style="width:${w * 100}%" title="${t} ${Math.round(w * 100)}%"></i>`;
  $("#eixos").innerHTML = Object.entries(ax.eixos).map(([k, v]) => `<div class="bar"><span>${esc(k)}</span>
      <div class="stack">${seg(v.VFCN[0], "v", "V")}${seg(v.VFCN[1], "f", "F")}${seg(v.VFCN[2], "c", "C")}${seg(v.VFCN[3], "n", "N")}</div>
      <b class="small">${esc(v.estado)}</b></div>`).join("")
    + `<p class="small">Encontro dos eixos (∧): (${ax.encontro_dos_eixos.VFCN.join(", ")}) · acoplamento provado: ${esc(ax.acoplamento_provado.join(", ") || "nenhum, eixos independentes")}</p>`
    + `<p class="small muted">Legenda: <span class="v">■</span> V <span class="f">■</span> F <span class="c">■</span> C <span class="n">■</span> N</p>`;
  const c = await api("/api/convergencia");
  if (!c.available) { $("#conv").textContent = "indisponível: " + (c.reason || ""); return; }
  const cs = c.summary;
  $("#conv").innerHTML = Object.entries(cs.linhas).map(([k, v]) => `<div class="bar"><span>${esc(k)}</span><div><i style="width:${+v}%"></i></div><b>${+v}%</b></div>`).join("")
    + `<p class="small">CLOSED_MATH V/F/C/N ${esc(JSON.stringify(cs.CLOSED_MATH["V/F/C/N"]))} · quantitativo ${+cs.CLOSED_MATH.quantitativo}% · residual: ${esc(cs.residual.join(", "))}</p>`;
}

// conversa
function addMsg(who, html) {
  const d = document.createElement("div"); d.className = "msg " + who;
  d.innerHTML = `<div class="who">${who === "user" ? "você" : "Shanti OS"}</div>${html}`;
  $("#log").appendChild(d); $("#log").scrollTop = 1e9;
}
async function askText(text) {
  addMsg("user", esc(text));
  try { const r = await api("/api/conversa", {text, conversation: CONV}); addMsg("bot", md(r.text) + `<div class="muted small">motor: ${esc(r.engine)}</div>`); }
  catch (e) { addMsg("bot", `<span class="REFUTADA">erro:</span> ${esc(e.message)}`); }
}
$("#ask").onsubmit = e => { e.preventDefault(); const t = $("#q").value.trim(); if (t) { $("#q").value = ""; askText(t); } };
$("#q").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#ask").requestSubmit(); } };

// grafo
async function loadGraph() {
  const g = await api("/api/grafo");
  const groups = {raiz: "Raiz", portao: "Portões", linha: "Linhas", obrigacao: "Pontes, produtores e ligações", declaracao: "Declarações Lean"};
  $("#tree").innerHTML = Object.entries(groups).map(([t, h]) => `<div class="h">${h}</div>` +
    g.nodes.filter(n => n.type === t).map(n => `<div data-id="${esc(n.id)}">${esc(n.id.replace(/^(decl|linha):/, ""))}${n.state ? ` <span class="muted small">${esc(n.state)}</span>` : ""}</div>`).join("")).join("");
  $("#tree").querySelectorAll("[data-id]").forEach(d => d.onclick = () => showNode(d.dataset.id));
}
async function showNode(id) {
  const n = await api("/api/no?id=" + encodeURIComponent(id));
  const link = xs => xs.map(x => `<span class="link" data-id="${esc(x)}">${esc(x)}</span>`).join(", ") || "—";
  const pv = n.provenance || n.gate_provenance;
  const rows = Object.entries(n).filter(([k, v]) => !["depends_on", "used_by", "transitive_dependencies", "transitive_dependents", "provenance", "gate_provenance", "judge"].includes(k) && v !== null && v !== "")
    .map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(typeof v === "object" ? JSON.stringify(v) : v)}</td></tr>`).join("");
  $("#node").innerHTML = `<h3>${esc(n.id)}</h3>` +
    (n.judge ? `<p>Juiz: <span class="state ${esc(n.judge.final_state)}">${esc(n.judge.final_state)}</span> ${esc(n.judge.final_state_reason)}</p><p class="small muted">Juiz: ${esc(n.judge.judge_label)}</p>` : "") +
    (n.state ? `<p>Estado: <span class="state ${esc(n.state)}">${esc(n.state)}</span> ${esc(n.state_reason)}</p>` : "") +
    (pv ? `<p class="small">Fonte: ${pv.url ? `<a class="link" href="${esc(pv.url)}" target="_blank" rel="noopener">${esc(pv.path)}${pv.line ? ":" + pv.line : ""}</a>` : esc(pv.path)} · blob <code>${esc((pv.blob || "").slice(0, 12))}</code> · commit <code>${esc((pv.commit || "").slice(0, 12))}</code></p>` : "") +
    `<table>${rows}</table><p><b>Depende de:</b> ${link(n.depends_on)}</p><p><b>Usado por:</b> ${link(n.used_by)}</p>
     <p class="small muted">Transitivo ↓ ${n.transitive_dependencies.length} · ↑ ${n.transitive_dependents.length}</p>`;
  $("#node").querySelectorAll(".link[data-id]").forEach(a => a.onclick = () => showNode(a.dataset.id));
}

// processos
async function loadProcs() {
  const p = await api("/api/programas");
  $("#engine").textContent = "motor de conversa: " + p.engine + (p.engine_warning ? " · " + p.engine_warning : "");
  $("#progs").innerHTML = Object.entries(p.programs).map(([k, d]) =>
    `<div class="bar"><button data-p="${esc(k)}">${esc(k)}</button><span style="width:auto" class="muted">${esc(d)}</span></div>`).join("");
  $("#progs").querySelectorAll("button").forEach(b => b.onclick = async () => {
    const defaults = {rota: {target: "FINAL_ROOT"}, no: {id: "O1m"}, cota: {cota: "O1m", nmax: 100, prec: 40},
                      logica: {expr: "O1m ∧ B1"}, agente: {}};
    let args = {};
    if (b.dataset.p in defaults) {
      const t = prompt("argumentos (JSON)", JSON.stringify(defaults[b.dataset.p]));
      if (t === null) return;
      try { args = JSON.parse(t || "{}"); } catch (e) { alert("JSON inválido"); return; }
    }
    const r = await api("/api/programas/rodar", {program: b.dataset.p, args});
    $("#procs").innerHTML = `<pre>${esc(JSON.stringify(r, null, 1).slice(0, 20000))}</pre>`;
    loadProcsTable();
  });
  loadProcsTable(p.processes);
}
async function loadProcsTable(list) {
  list = list || (await api("/api/programas")).processes;
  $("#procs").insertAdjacentHTML("afterbegin", `<table class="small"><tr><th>pid</th><th>programa</th><th>status</th><th>s</th><th>saída sha256</th></tr>` +
    list.slice().reverse().map(x => `<tr><td>${x.pid}</td><td>${esc(x.program)} ${esc(JSON.stringify(x.args))}</td><td>${esc(x.status)}</td><td>${esc(x.seconds)}</td><td><code>${esc((x.output_sha256 || "").slice(0, 16))}</code></td></tr>`).join("") + "</table>");
}

// diário
async function loadJournal() {
  const j = await api("/api/diario?n=100");
  $("#journal").innerHTML = `<p>Cadeia ${j.verify.ok ? "íntegra" : "QUEBRADA na entrada " + esc(j.verify.broken_at)} · ${esc(j.verify.length || 0)} entradas</p>` +
    j.tail.slice().reverse().map(e => `<details><summary>#${e.seq} ${esc(e.kind)} · ${esc(e.at)} · <code>${esc(e.hash.slice(0, 12))}</code></summary><pre>${esc(JSON.stringify(e.payload, null, 1))}</pre></details>`).join("");
}

loadPanel().catch(e => $("#root").textContent = "Erro ao carregar o estado: " + e.message);
addMsg("bot", md("Escreva `ajuda` para ver o que posso fazer. Comece por `estado` ou `rota FINAL_ROOT`."));
api("/api/programas").then(p => $("#engine").textContent = "motor de conversa: " + p.engine + (p.engine_warning ? " · " + p.engine_warning : ""));
