const PROVIDER_META = {
  google: { label: "Google", color: "#2563eb" },
  openai: { label: "OpenAI", color: "#0f766e" },
  anthropic: { label: "Anthropic", color: "#b45309" },
  qwen: { label: "Qwen", color: "#7c3aed" },
  "meta-llama": { label: "Meta", color: "#0284c7" },
  mistralai: { label: "Mistral", color: "#dc2626" },
};

const FIRST_PASS = [
  { model: "google/gemini-2.5-pro", intended_count: 56, lure_count: 18, other_count: 4, total: 78, intended_pct: 71.8, lure_pct: 23.1, other_pct: 5.1 },
  { model: "openai/gpt-5.6-sol", intended_count: 54, lure_count: 19, other_count: 5, total: 78, intended_pct: 69.2, lure_pct: 24.4, other_pct: 6.4 },
  { model: "google/gemini-2.5-flash", intended_count: 45, lure_count: 31, other_count: 2, total: 78, intended_pct: 57.7, lure_pct: 39.7, other_pct: 2.6 },
  { model: "anthropic/claude-sonnet-5", intended_count: 38, lure_count: 32, other_count: 8, total: 78, intended_pct: 48.7, lure_pct: 41.0, other_pct: 10.3 },
  { model: "qwen/qwen3-vl-8b-instruct", intended_count: 35, lure_count: 32, other_count: 11, total: 78, intended_pct: 44.9, lure_pct: 41.0, other_pct: 14.1 },
  { model: "openai/gpt-4o", intended_count: 33, lure_count: 37, other_count: 8, total: 78, intended_pct: 42.3, lure_pct: 47.4, other_pct: 10.3 },
  { model: "meta-llama/llama-4-maverick", intended_count: 31, lure_count: 35, other_count: 12, total: 78, intended_pct: 39.7, lure_pct: 44.9, other_pct: 15.4 },
  { model: "qwen/qwen3-vl-235b-a22b-instruct", intended_count: 31, lure_count: 40, other_count: 7, total: 78, intended_pct: 39.7, lure_pct: 51.3, other_pct: 9.0 },
  { model: "mistralai/mistral-small-3.2-24b-instruct", intended_count: 29, lure_count: 36, other_count: 13, total: 78, intended_pct: 37.2, lure_pct: 46.2, other_pct: 16.7 },
  { model: "google/gemma-3-27b-it", intended_count: 28, lure_count: 42, other_count: 8, total: 78, intended_pct: 35.9, lure_pct: 53.8, other_pct: 10.3 },
  { model: "qwen/qwen2.5-vl-72b-instruct", intended_count: 26, lure_count: 43, other_count: 9, total: 78, intended_pct: 33.3, lure_pct: 55.1, other_pct: 11.5 },
  { model: "meta-llama/llama-4-scout", intended_count: 25, lure_count: 40, other_count: 13, total: 78, intended_pct: 32.1, lure_pct: 51.3, other_pct: 16.7 },
  { model: "openai/gpt-4o-mini", intended_count: 23, lure_count: 36, other_count: 19, total: 78, intended_pct: 29.5, lure_pct: 46.2, other_pct: 24.4 },
];

const FIRST_PASS_ALL = {
  model: "All models (13 LVLMs)",
  intended_count: 454,
  lure_count: 441,
  other_count: 119,
  total: 1014,
  intended_pct: 44.8,
  lure_pct: 43.5,
  other_pct: 11.7,
};

const HINTS = [
  { event: "Correction (diagnostic hint)", shortLabel: "Diagnostic correction (all)", scope: "Trial 1 paired neutral", riddles: 74, pairs: 525, hint: "18.3%", neutral: "9.0%", diff: "+9.3 [+5.6, +13.2]", val: 9.3, lo: 5.6, hi: 13.2, positive: true },
  { event: "Correction (matched-layout sensitivity)", shortLabel: "Diagnostic (matched layout)", scope: "Matched boxes, Trials 1 & 2", riddles: 22, pairs: 481, hint: "20.8%", neutral: "10.2%", diff: "+6.6 [+2.8, +10.8]", val: 6.6, lo: 2.8, hi: 10.8, positive: true },
  { event: "Switch to named lure (misleading hint)", shortLabel: "Misleading switch (all)", scope: "Trial 1 paired neutral", riddles: 74, pairs: 541, hint: "6.8%", neutral: "4.4%", diff: "+2.4 [+0.6, +4.2]", val: 2.4, lo: 0.6, hi: 4.2, positive: true },
  { event: "Switch to named lure (matched-layout sensitivity)", shortLabel: "Misleading (matched layout)", scope: "Matched boxes, Trials 1 & 2", riddles: 18, pairs: 364, hint: "8.2%", neutral: "5.7%", diff: "+1.5 [-0.6, +3.8]", val: 1.5, lo: -0.6, hi: 3.8, positive: false },
  { event: "Unmarked clean repeat switch", shortLabel: null, scope: "Trial 1 repeat baseline", riddles: 78, pairs: 1014, hint: "5.2%", neutral: "—", diff: "53 / 1,014 switched", val: null, lo: null, hi: null, positive: false },
];

const BY_MODEL = [
  { model: "google/gemini-2.5-pro", fl_rec: 94, fl_pri: 94, all_rec: 492, all_pri: 492, pri_miss: 0 },
  { model: "openai/gpt-5.6-sol", fl_rec: 91, fl_pri: 91, all_rec: 474, all_pri: 474, pri_miss: 3 },
  { model: "google/gemini-2.5-flash", fl_rec: 76, fl_pri: 75, all_rec: 421, all_pri: 416, pri_miss: 10 },
  { model: "anthropic/claude-sonnet-5", fl_rec: 63, fl_pri: 63, all_rec: 340, all_pri: 340, pri_miss: 0 },
  { model: "qwen/qwen3-vl-8b-instruct", fl_rec: 59, fl_pri: 59, all_rec: 307, all_pri: 307, pri_miss: 0 },
  { model: "openai/gpt-4o", fl_rec: 57, fl_pri: 49, all_rec: 333, all_pri: 325, pri_miss: 21 },
  { model: "qwen/qwen3-vl-235b-a22b-instruct", fl_rec: 53, fl_pri: 53, all_rec: 283, all_pri: 283, pri_miss: 0 },
  { model: "meta-llama/llama-4-maverick", fl_rec: 50, fl_pri: 50, all_rec: 252, all_pri: 252, pri_miss: 2 },
  { model: "mistralai/mistral-small-3.2-24b-instruct", fl_rec: 49, fl_pri: 49, all_rec: 258, all_pri: 258, pri_miss: 0 },
  { model: "qwen/qwen2.5-vl-72b-instruct", fl_rec: 46, fl_pri: 46, all_rec: 235, all_pri: 235, pri_miss: 0 },
  { model: "google/gemma-3-27b-it", fl_rec: 45, fl_pri: 45, all_rec: 241, all_pri: 241, pri_miss: 0 },
  { model: "meta-llama/llama-4-scout", fl_rec: 44, fl_pri: 43, all_rec: 231, all_pri: 230, pri_miss: 1 },
  { model: "openai/gpt-4o-mini", fl_rec: 39, fl_pri: 37, all_rec: 191, all_pri: 181, pri_miss: 30 },
].map((row) => ({
  ...row,
  fl_rec_pct: (100 * row.fl_rec) / 131,
  all_rec_pct: (100 * row.all_rec) / 675,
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

  container.innerHTML = `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="First-pass response distribution across 13 models">${gridLines}${bars}</svg>`;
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
