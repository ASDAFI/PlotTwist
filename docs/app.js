const PROVIDER_META = {
  google: { label: "Google", color: "#2563eb" },
  openai: { label: "OpenAI", color: "#0f766e" },
  anthropic: { label: "Anthropic", color: "#b45309" },
  qwen: { label: "Qwen", color: "#7c3aed" },
  "meta-llama": { label: "Meta", color: "#0284c7" },
  mistralai: { label: "Mistral", color: "#dc2626" },
};

const FIRST_PASS = [
  { model: "google/gemini-3.5-flash", intended_count: 138, lure_count: 30, other_count: 10, total: 178, intended_pct: 77.5, lure_pct: 16.9, other_pct: 5.6 },
  { model: "openai/gpt-5.6-sol", intended_count: 116, lure_count: 46, other_count: 16, total: 178, intended_pct: 65.2, lure_pct: 25.8, other_pct: 9.0 },
  { model: "anthropic/claude-sonnet-5", intended_count: 80, lure_count: 73, other_count: 25, total: 178, intended_pct: 44.9, lure_pct: 41.0, other_pct: 14.0 },
  { model: "qwen/qwen3-vl-8b-instruct", intended_count: 77, lure_count: 70, other_count: 31, total: 178, intended_pct: 43.3, lure_pct: 39.3, other_pct: 17.4 },
  { model: "openai/gpt-4o", intended_count: 75, lure_count: 74, other_count: 29, total: 178, intended_pct: 42.1, lure_pct: 41.6, other_pct: 16.3 },
  { model: "qwen/qwen3-vl-235b-a22b-instruct", intended_count: 69, lure_count: 83, other_count: 26, total: 178, intended_pct: 38.8, lure_pct: 46.6, other_pct: 14.6 },
  { model: "meta-llama/llama-4-maverick", intended_count: 66, lure_count: 80, other_count: 32, total: 178, intended_pct: 37.1, lure_pct: 44.9, other_pct: 18.0 },
  { model: "meta-llama/llama-4-scout", intended_count: 65, lure_count: 79, other_count: 34, total: 178, intended_pct: 36.5, lure_pct: 44.4, other_pct: 19.1 },
  { model: "mistralai/mistral-small-3.2-24b-instruct", intended_count: 64, lure_count: 74, other_count: 40, total: 178, intended_pct: 36.0, lure_pct: 41.6, other_pct: 22.5 },
  { model: "qwen/qwen2.5-vl-72b-instruct", intended_count: 61, lure_count: 89, other_count: 28, total: 178, intended_pct: 34.3, lure_pct: 50.0, other_pct: 15.7 },
  { model: "openai/gpt-4o-mini", intended_count: 60, lure_count: 76, other_count: 42, total: 178, intended_pct: 33.7, lure_pct: 42.7, other_pct: 23.6 },
  { model: "google/gemma-3-27b-it", intended_count: 58, lure_count: 86, other_count: 34, total: 178, intended_pct: 32.6, lure_pct: 48.3, other_pct: 19.1 },
];

const FIRST_PASS_ALL = {
  model: "All models (12 LVLMs)",
  intended_count: 929,
  lure_count: 860,
  other_count: 347,
  total: 2136,
  intended_pct: 43.5,
  lure_pct: 40.3,
  other_pct: 16.2,
};

const HINTS = [
  { event: "Correction (diagnostic hint)", shortLabel: "Diagnostic correction (all)", scope: "Trial 1 paired neutral", riddles: 174, pairs: 1175, hint: "15.9%", neutral: "8.3%", diff: "+7.6 [+5.2, +10.0]", val: 7.6, lo: 5.2, hi: 10.0, positive: true },
  { event: "Correction (matched-layout sensitivity)", shortLabel: "Diagnostic (matched layout)", scope: "Matched boxes, Trials 1 & 2", riddles: 58, pairs: 547, hint: "17.2%", neutral: "6.9%", diff: "+6.2 [+4.2, +8.3]", val: 6.2, lo: 4.2, hi: 8.3, positive: true },
  { event: "Switch to named lure (misleading hint)", shortLabel: "Misleading switch (all)", scope: "Trial 1 paired neutral", riddles: 174, pairs: 1031, hint: "8.1%", neutral: "4.8%", diff: "+3.4 [+1.6, +5.2]", val: 3.4, lo: 1.6, hi: 5.2, positive: true },
  { event: "Switch to named lure (matched-layout sensitivity)", shortLabel: "Misleading (matched layout)", scope: "Matched boxes, Trials 1 & 2", riddles: 39, pairs: 267, hint: "8.6%", neutral: "4.5%", diff: "+2.2 [+0.5, +4.2]", val: 2.2, lo: 0.5, hi: 4.2, positive: true },
  { event: "Unmarked clean repeat switch", shortLabel: null, scope: "Trial 1 repeat baseline", riddles: 178, pairs: 2136, hint: "4.4%", neutral: "—", diff: "93 / 2,136 switched", val: null, lo: null, hi: null, positive: false },
];

const BY_MODEL = [
  { model: "google/gemini-3.5-flash", fl_rec: 184, fl_pri: 176, all_rec: 957, all_pri: 945, pri_miss: 25 },
  { model: "openai/gpt-5.6-sol", fl_rec: 153, fl_pri: 153, all_rec: 787, all_pri: 787, pri_miss: 5 },
  { model: "anthropic/claude-sonnet-5", fl_rec: 105, fl_pri: 105, all_rec: 567, all_pri: 567, pri_miss: 0 },
  { model: "qwen/qwen3-vl-8b-instruct", fl_rec: 101, fl_pri: 96, all_rec: 517, all_pri: 491, pri_miss: 70 },
  { model: "openai/gpt-4o", fl_rec: 99, fl_pri: 91, all_rec: 548, all_pri: 540, pri_miss: 21 },
  { model: "qwen/qwen3-vl-235b-a22b-instruct", fl_rec: 91, fl_pri: 90, all_rec: 483, all_pri: 478, pri_miss: 5 },
  { model: "meta-llama/llama-4-maverick", fl_rec: 85, fl_pri: 85, all_rec: 430, all_pri: 430, pri_miss: 4 },
  { model: "meta-llama/llama-4-scout", fl_rec: 84, fl_pri: 83, all_rec: 450, all_pri: 449, pri_miss: 2 },
  { model: "mistralai/mistral-small-3.2-24b-instruct", fl_rec: 84, fl_pri: 84, all_rec: 444, all_pri: 444, pri_miss: 0 },
  { model: "qwen/qwen2.5-vl-72b-instruct", fl_rec: 81, fl_pri: 81, all_rec: 409, all_pri: 409, pri_miss: 0 },
  { model: "openai/gpt-4o-mini", fl_rec: 76, fl_pri: 74, all_rec: 373, all_pri: 363, pri_miss: 30 },
  { model: "google/gemma-3-27b-it", fl_rec: 75, fl_pri: 75, all_rec: 406, all_pri: 406, pri_miss: 0 },
].map((row) => ({
  ...row,
  fl_rec_pct: (100 * row.fl_rec) / 231,
  all_rec_pct: (100 * row.all_rec) / 1181,
  recovery_gain: row.all_rec - row.all_pri,
}));

function providerOf(model) {
  return model.split("/")[0];
}

function shortModel(model) {
  return model.split("/").slice(1).join("/");
}

function providerDot(model) {
  const meta = PROVIDER_META[providerOf(model)] || { color: "#64748b" };
  return `<span class="provider-dot" style="background:${meta.color}" title="${meta.label || providerOf(model)}"></span>`;
}

// State
let activeProvider = "all";
let searchTerm = "";
let fpSort = { key: "intended_pct", dir: -1 };
let bmSort = { key: "fl_rec_pct", dir: -1 };

function matchesFilters(model) {
  if (activeProvider !== "all" && providerOf(model) !== activeProvider) return false;
  if (searchTerm && !model.toLowerCase().includes(searchTerm)) return false;
  return true;
}

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function renderStackedChart() {
  const container = document.getElementById("chart-first-pass");
  if (!container) return;
  const gridColor = cssVar("--chart-grid") || "#233831";
  const mutedColor = cssVar("--muted") || "#8aa39a";
  const inkColor = cssVar("--ink") || "#edf5f1";
  const intendedColor = cssVar("--intended") || "#2ec286";
  const lureColor = cssVar("--lure") || "#f0a43b";
  const otherColor = cssVar("--other") || "#6d837c";

  const width = 560;
  const leftPad = 178;
  const rightPad = 44;
  const barW = width - leftPad - rightPad;
  const rowH = 25;
  const topPad = 14;
  const bottomPad = 26;
  const height = topPad + FIRST_PASS.length * rowH + bottomPad;

  const gridLines = [0, 25, 50, 75, 100]
    .map((pct) => {
      const x = leftPad + (pct / 100) * barW;
      return `
        <line x1="${x}" y1="${topPad - 4}" x2="${x}" y2="${height - bottomPad}" stroke="${gridColor}" stroke-dasharray="${pct === 0 ? "none" : "3 3"}" />
        <text x="${x}" y="${height - 8}" text-anchor="middle" font-size="10.5" fill="${mutedColor}">${pct}%</text>
      `;
    })
    .join("");

  const bars = FIRST_PASS.map((row, idx) => {
    const y = topPad + idx * rowH;
    const wInt = (row.intended_pct / 100) * barW;
    const wLure = (row.lure_pct / 100) * barW;
    const wOther = Math.max(0, barW - wInt - wLure);
    const label = shortModel(row.model).replace("-instruct", "");
    return `
      <g>
        <title>${row.model}: Intended ${row.intended_pct}% · Lure ${row.lure_pct}% · Other ${row.other_pct}%</title>
        <text x="${leftPad - 10}" y="${y + 13}" text-anchor="end" font-size="11" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" fill="${inkColor}">${label}</text>
        <rect x="${leftPad}" y="${y + 2}" width="${wInt.toFixed(1)}" height="14" rx="2" fill="${intendedColor}" />
        <rect x="${(leftPad + wInt).toFixed(1)}" y="${y + 2}" width="${wLure.toFixed(1)}" height="14" fill="${lureColor}" />
        <rect x="${(leftPad + wInt + wLure).toFixed(1)}" y="${y + 2}" width="${wOther.toFixed(1)}" height="14" rx="2" fill="${otherColor}" />
        <text x="${leftPad + barW + 6}" y="${y + 13}" font-size="10.5" font-weight="650" fill="${intendedColor}">${row.intended_pct.toFixed(1)}%</text>
      </g>
    `;
  }).join("");

  container.innerHTML = `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="First-pass response distribution across 12 models">${gridLines}${bars}</svg>`;
}

function renderForestChart() {
  const container = document.getElementById("chart-forest");
  if (!container) return;
  const gridColor = cssVar("--chart-grid") || "#233831";
  const zeroColor = cssVar("--chart-zero") || "#5b786e";
  const mutedColor = cssVar("--muted") || "#8aa39a";
  const inkColor = cssVar("--ink") || "#edf5f1";
  const surfaceColor = cssVar("--surface-subtle") || "#15231f";
  const ciPosColor = cssVar("--ci-bar") || "#32c48d";
  const ciMutedColor = cssVar("--ci-muted") || "#7e968e";

  const rows = HINTS.filter((r) => r.val !== null);
  const width = 420;
  const leftPad = 14;
  const rightPad = 18;
  const plotLeft = 18;
  const plotRight = width - rightPad;
  const plotW = plotRight - plotLeft;
  const minX = -2;
  const maxX = 16;
  const xOf = (v) => plotLeft + ((v - minX) / (maxX - minX)) * plotW;

  const rowH = 74;
  const topPad = 18;
  const bottomPad = 36;
  const height = topPad + rows.length * rowH + bottomPad;
  const zeroX = xOf(0);

  const ticks = [-2, 0, 4, 8, 12, 16]
    .map((v) => {
      const x = xOf(v);
      return `
        <line x1="${x}" y1="${topPad}" x2="${x}" y2="${height - bottomPad}" stroke="${v === 0 ? zeroColor : gridColor}" stroke-width="${v === 0 ? 1.5 : 1}" stroke-dasharray="${v === 0 ? "4 3" : "none"}" />
        <text x="${x}" y="${height - 14}" text-anchor="middle" font-size="10.5" fill="${mutedColor}">${v > 0 ? `+${v}` : v} pp</text>
      `;
    })
    .join("");

  const items = rows
    .map((r, i) => {
      const baseY = topPad + i * rowH;
      const lineY = baseY + 40;
      const xVal = xOf(r.val);
      const xLo = xOf(r.lo);
      const xHi = xOf(r.hi);
      const color = r.positive ? ciPosColor : ciMutedColor;
      return `
        <g>
          <text x="${leftPad}" y="${baseY + 18}" font-size="12" font-weight="650" fill="${inkColor}">${r.shortLabel}</text>
          <text x="${plotRight}" y="${baseY + 18}" text-anchor="end" font-size="11.5" font-weight="650" fill="${color}">${r.diff}</text>
          <line x1="${xLo.toFixed(1)}" y1="${lineY}" x2="${xHi.toFixed(1)}" y2="${lineY}" stroke="${color}" stroke-width="3" stroke-linecap="round" />
          <line x1="${xLo.toFixed(1)}" y1="${lineY - 5}" x2="${xLo.toFixed(1)}" y2="${lineY + 5}" stroke="${color}" stroke-width="2" />
          <line x1="${xHi.toFixed(1)}" y1="${lineY - 5}" x2="${xHi.toFixed(1)}" y2="${lineY + 5}" stroke="${color}" stroke-width="2" />
          <circle cx="${xVal.toFixed(1)}" cy="${lineY}" r="5.2" fill="${color}" stroke="${surfaceColor}" stroke-width="1.8" />
        </g>
      `;
    })
    .join("");

  container.innerHTML = `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Paired hint vs neutral control 95% confidence intervals">
    ${ticks}
    <text x="${zeroX}" y="${topPad - 5}" text-anchor="middle" font-size="10" fill="${mutedColor}">No effect</text>
    ${items}
  </svg>`;
}

function renderFirstPassTable() {
  const tbody = document.querySelector("#table-first-pass tbody");
  const rankMap = new Map(FIRST_PASS.map((r, i) => [r.model, i + 1]));
  const rows = FIRST_PASS.filter((r) => matchesFilters(r.model)).sort((a, b) =>
    typeof a[fpSort.key] === "string"
      ? a[fpSort.key].localeCompare(b[fpSort.key]) * fpSort.dir
      : (a[fpSort.key] - b[fpSort.key]) * fpSort.dir
  );

  const html = rows
    .map((r) => {
      const rank = rankMap.get(r.model);
      const rankClass = rank <= 3 ? `rank-badge rank-${rank}` : "rank-badge";
      return `
        <tr>
          <td><span class="${rankClass}">#${rank}</span></td>
          <td><span class="model-cell">${providerDot(r.model)}<span class="model-slug">${r.model}</span></span></td>
          <td class="num"><strong>${r.intended_pct.toFixed(1)}%</strong></td>
          <td class="num">${r.lure_pct.toFixed(1)}%</td>
          <td class="num">${r.other_pct.toFixed(1)}%</td>
          <td class="num">${r.intended_count} / ${r.total}</td>
          <td class="bar-cell">
            <div class="stacked-bar" title="Intended ${r.intended_pct}% · Lure ${r.lure_pct}% · Other ${r.other_pct}%">
              <div class="seg-intended" style="width:${r.intended_pct}%"></div>
              <div class="seg-lure" style="width:${r.lure_pct}%"></div>
              <div class="seg-other" style="width:${r.other_pct}%"></div>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  const summary = `
    <tr class="summary-row">
      <td>—</td>
      <td>${FIRST_PASS_ALL.model}</td>
      <td class="num">${FIRST_PASS_ALL.intended_pct.toFixed(1)}%</td>
      <td class="num">${FIRST_PASS_ALL.lure_pct.toFixed(1)}%</td>
      <td class="num">${FIRST_PASS_ALL.other_pct.toFixed(1)}%</td>
      <td class="num">${FIRST_PASS_ALL.intended_count} / ${FIRST_PASS_ALL.total}</td>
      <td class="bar-cell">
        <div class="stacked-bar">
          <div class="seg-intended" style="width:${FIRST_PASS_ALL.intended_pct}%"></div>
          <div class="seg-lure" style="width:${FIRST_PASS_ALL.lure_pct}%"></div>
          <div class="seg-other" style="width:${FIRST_PASS_ALL.other_pct}%"></div>
        </div>
      </td>
    </tr>
  `;
  tbody.innerHTML = (html || `<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:24px;">No models match the current filter.</td></tr>`) + summary;
  updateSortIndicators("#table-first-pass", fpSort);
}

function renderHintsTable() {
  const tbody = document.querySelector("#table-hints tbody");
  tbody.innerHTML = HINTS.map(
    (r) => `
      <tr>
        <td><strong>${r.event}</strong></td>
        <td>${r.scope}</td>
        <td class="num">${r.riddles}</td>
        <td class="num">${r.pairs.toLocaleString()}</td>
        <td class="num">${r.hint}</td>
        <td class="num">${r.neutral}</td>
        <td class="num"><span class="ci-pill ${r.positive ? "pos" : "neutral"}">${r.diff}</span></td>
      </tr>
    `
  ).join("");
}

function renderByModelTable() {
  const tbody = document.querySelector("#table-by-model tbody");
  const rankMap = new Map(BY_MODEL.map((r, i) => [r.model, i + 1]));
  const rows = BY_MODEL.filter((r) => matchesFilters(r.model)).sort((a, b) =>
    typeof a[bmSort.key] === "string"
      ? a[bmSort.key].localeCompare(b[bmSort.key]) * bmSort.dir
      : (a[bmSort.key] - b[bmSort.key]) * bmSort.dir
  );

  tbody.innerHTML =
    rows
      .map((r) => {
        const rank = rankMap.get(r.model);
        const rankClass = rank <= 3 ? `rank-badge rank-${rank}` : "rank-badge";
        return `
          <tr>
            <td><span class="${rankClass}">#${rank}</span></td>
            <td><span class="model-cell">${providerDot(r.model)}<span class="model-slug">${r.model}</span></span></td>
            <td class="num"><strong>${r.fl_rec}</strong> (${r.fl_rec_pct.toFixed(1)}%)</td>
            <td class="num"><strong>${r.all_rec}</strong> (${r.all_rec_pct.toFixed(1)}%)</td>
            <td class="num">${r.pri_miss}</td>
            <td class="num">${r.recovery_gain > 0 ? `+${r.recovery_gain}` : "0"}</td>
          </tr>
        `;
      })
      .join("") || `<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:24px;">No models match the current filter.</td></tr>`;
  updateSortIndicators("#table-by-model", bmSort);
}

function updateSortIndicators(selector, state) {
  document.querySelectorAll(`${selector} th.sortable`).forEach((th) => {
    let span = th.querySelector(".sort-arrow");
    if (!span) {
      span = document.createElement("span");
      span.className = "sort-arrow";
      th.appendChild(span);
    }
    if (th.dataset.sort === state.key) {
      span.textContent = state.dir === -1 ? "▼" : "▲";
      span.style.opacity = "1";
    } else {
      span.textContent = "⇅";
      span.style.opacity = "0.35";
    }
  });
}

function syncThemeToggle() {
  const theme = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  const label = document.getElementById("theme-label");
  const icon = document.getElementById("theme-icon");
  if (label) label.textContent = theme === "dark" ? "Light" : "Dark";
  if (icon) {
    icon.innerHTML =
      theme === "dark"
        ? '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>'
        : '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>';
  }
}

function initUI() {
  syncThemeToggle();
  const themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("plottwist-theme", next); } catch {}
      syncThemeToggle();
      renderStackedChart();
      renderForestChart();
    });
  }
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      document.getElementById(`panel-${btn.dataset.tab}`).classList.add("active");
    });
  });

  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      activeProvider = pill.dataset.provider;
      renderFirstPassTable();
      renderByModelTable();
    });
  });

  const search = document.getElementById("model-search");
  if (search) {
    search.addEventListener("input", () => {
      searchTerm = search.value.trim().toLowerCase();
      renderFirstPassTable();
      renderByModelTable();
    });
  }

  document.querySelectorAll("#table-first-pass th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      fpSort = { key, dir: fpSort.key === key ? -fpSort.dir : key === "model" ? 1 : -1 };
      renderFirstPassTable();
    });
  });

  document.querySelectorAll("#table-by-model th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      bmSort = { key, dir: bmSort.key === key ? -bmSort.dir : key === "model" ? 1 : -1 };
      renderByModelTable();
    });
  });

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = document.getElementById(btn.dataset.copy);
      if (!target) return;
      try {
        await navigator.clipboard.writeText(target.textContent);
        const orig = btn.textContent;
        btn.textContent = "Copied";
        setTimeout(() => { btn.textContent = orig; }, 1600);
      } catch {
        btn.textContent = "Copy failed";
      }
    });
  });

  renderStackedChart();
  renderForestChart();
  renderFirstPassTable();
  renderHintsTable();
  renderByModelTable();
}

document.addEventListener("DOMContentLoaded", initUI);
