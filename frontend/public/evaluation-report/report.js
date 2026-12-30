const data = window.PODFLOW_EVALUATION;
const local = data.local;
const groq = data.groq;
if (new URLSearchParams(location.search).has("embedded")) document.documentElement.classList.add("embedded");
const percent = value => `${(value * 100).toFixed(1)}%`;
const seconds = value => `${(value / 1000).toFixed(1)}s`;
const escapeText = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
const stats = [
  ["Questions evaluated", 40, "", "40 per configuration"],
  ["Local behavior accuracy", 17.5, "%", "7 of 40 cases"],
  ["Groq behavior accuracy", 60, "%", "24 of 40 cases"],
  ["Groq completed turns", 35, " / 40", "5 limited by provider quota"],
];
document.querySelector("#stats").innerHTML = stats.map(([label, value, suffix, detail]) => `<div class="stat"><div class="stat-label">${label}</div><div class="stat-value" data-number="${value}" data-suffix="${suffix}">${value}${suffix}</div><div class="stat-detail">${detail}</div></div>`).join("");
const behavior = [["Local · Phi-4 Mini", local.summary.metrics.behavior_accuracy.mean], ["Groq · Qwen 3.8", groq.summary.metrics.behavior_accuracy.mean]];
document.querySelector("#behavior-chart").innerHTML = behavior.map(([name,value], i) => `<div class="bar-row"><div class="bar-meta"><span>${name}</span><span>${percent(value)}</span></div><div class="track"><div class="bar ${i ? "alt" : ""}" data-width="${value * 100}"></div></div></div>`).join("");
const latencies = [["Local P50",local.summary.completed_latency_ms.p50,0],["Local P95",local.summary.completed_latency_ms.p95,1],["Groq P50",groq.summary.completed_latency_ms.p50,0],["Groq P95",groq.summary.completed_latency_ms.p95,1]];
document.querySelector("#latency-chart").innerHTML = `<div class="legend"><span><i class="dot"></i>P50</span><span><i class="dot alt"></i>P95</span></div>` + latencies.map(([label,value,alt]) => `<div class="latency-row"><span>${label}</span><div class="track"><div class="bar ${alt ? "alt" : ""}" data-width="${value / 45000 * 100}"></div></div><strong>${seconds(value)}</strong></div>`).join("");
const metricLabels = [["correctness","Answer correctness"],["completeness","Answer completeness"],["retrieval_precision_at_5","Retrieval precision@5"],["retrieval_recall_at_5","Retrieval recall@5"],["retrieval_f1_at_5","Retrieval F1@5"],["mrr_at_5","MRR@5"],["citation_precision","Citation precision"],["citation_coverage","Citation coverage"],["unsupported_claim_rate","Unsupported claim rate"]];
document.querySelector("#metric-table").innerHTML = metricLabels.map(([key,label]) => {
  const value = summary => { const metric = summary.metrics[key]; return metric.mean == null ? "Unavailable" : `${percent(metric.mean)} <small>n=${metric.n}</small>`; };
  return `<tr><th scope="row">${label}</th><td>${value(local.summary)}</td><td>${value(groq.summary)}</td></tr>`;
}).join("");
document.querySelector("#outcome-chart").innerHTML = [local, groq].map((round, index) => {
  const label = index ? "Groq · Qwen 3.8" : "Local · Phi-4 Mini";
  const outcomes = round.cases.map(item => item.behavior === "failed" ? "failed" : item.behavior === "abstain" ? "abstained" : "answered");
  const counts = ["answered","abstained","failed"].map(type => `${outcomes.filter(item => item === type).length} ${type}`).join(", ");
  return `<div class="outcome-row"><div class="outcome-label">${label}</div><div class="waffle" role="img" aria-label="${label}: ${counts}">${outcomes.map(type => `<span class="square ${type}"></span>`).join("")}</div><div class="outcome-count">${counts}</div></div>`;
}).join("");
const types = [["overview","Overview"],["direct","Direct"],["detail","Detail"],["synthesis","Synthesis"],["insufficient","Insufficient"],["partial","Partial"]];
document.querySelector("#type-chart").innerHTML = types.map(([key,label]) => {
  const a = local.by_question_type[key].metrics.behavior_accuracy;
  const b = groq.by_question_type[key].metrics.behavior_accuracy;
  return `<div class="type-row"><span>${label} <small>n=${a.n}</small></span><div class="type-track"><span class="type-line"></span><span class="type-dot local" style="--position:${a.mean * 100}%" title="Local ${percent(a.mean)}"></span><span class="type-dot cloud" style="--position:${b.mean * 100}%" title="Groq ${percent(b.mean)}"></span></div><span class="type-values">${percent(a.mean)} / ${percent(b.mean)}</span></div>`;
}).join("");
const list = document.querySelector("#question-list");
const count = document.querySelector("#count");
const search = document.querySelector("#search");
let filter = "all";
function renderQuestions() {
  const term = search.value.trim().toLowerCase();
  const cases = local.cases.filter(item => (filter === "all" || item.question_type === filter) && (item.question + " " + item.expected_answer).toLowerCase().includes(term));
  count.textContent = `${cases.length} of ${local.cases.length} questions`;
  list.innerHTML = cases.map(item => {
    const cloud = groq.cases.find(c => c.case_id === item.case_id);
    const answer = (entry, title) => `<div class="answer"><span>${title}</span><p>${escapeText(entry.answer || "No answer returned.")}</p><small>${escapeText(entry.behavior === "failed" ? entry.metrics.reliability.failure_code || "Failed" : entry.behavior.replaceAll("_"," "))}</small></div>`;
    return `<details class="question"><summary><span class="q-id">${escapeText(item.case_id.toUpperCase())}</span><span>${escapeText(item.question)}</span></summary><div class="question-body"><div class="answer"><span>Expected answer</span><p>${escapeText(item.expected_answer)}</p></div>${answer(item,"Local · Phi-4 Mini")}${answer(cloud,"Groq · Qwen")}</div></details>`;
  }).join("") || '<p class="count">No questions match your search.</p>';
}
document.querySelectorAll("[data-filter]").forEach(button => button.addEventListener("click", () => {
  filter = button.dataset.filter;
  document.querySelectorAll("[data-filter]").forEach(item => { item.classList.toggle("active",item === button); item.setAttribute("aria-pressed", String(item === button)); });
  renderQuestions();
}));
search.addEventListener("input",renderQuestions);
renderQuestions();
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const reveal = entries => entries.forEach(entry => {
  if (!entry.isIntersecting) return;
  const element = entry.target;
  if (element.dataset.width) element.style.width = `${element.dataset.width}%`;
  if (element.dataset.number && !reduced) {
    const target = Number(element.dataset.number), suffix = element.dataset.suffix, start = performance.now();
    const tick = now => { const p = Math.min((now-start)/900,1), v = target * (1-Math.pow(1-p,3)); element.textContent = `${Number.isInteger(target) ? Math.round(v) : v.toFixed(1)}${suffix}`; if(p<1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }
  observer.unobserve(element);
});
const observer = new IntersectionObserver(reveal,{threshold:.15});
document.querySelectorAll("[data-width],[data-number]").forEach(element => observer.observe(element));
