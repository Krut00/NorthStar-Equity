const companySearch = document.getElementById('companySearch');
const searchButton = document.getElementById('searchButton');
const companyName = document.getElementById('companyName');
const chips = document.querySelectorAll('.chip');
const aiSummary = document.getElementById('aiSummary');
const assessmentText = document.getElementById('assessmentText');
const reasonsList = document.getElementById('reasonsList');
const warningsList = document.getElementById('warningsList');
const metricsTableBody = document.getElementById('metricsTableBody');
const liveStatus = document.getElementById('liveStatus');
const suggestionsBox = document.getElementById('companySuggestions');
const comboWrap = companySearch.closest('.autocomplete');
const benchmarkStanding = document.getElementById('benchmarkStanding');
const benchmarkSource = document.getElementById('benchmarkSource');
const benchmarkTableBody = document.getElementById('benchmarkTableBody');
const recommendationPill = document.getElementById('recommendationPill');
const recommendationText = document.getElementById('recommendationText');
const insightText = document.getElementById('insightText');
const prosList = document.getElementById('prosList');
const consList = document.getElementById('consList');
const peerIdeasList = document.getElementById('peerIdeasList');
const scoreBreakdown = document.getElementById('scoreBreakdown');
const cccStatus = document.getElementById('cccStatus');
const cccNote = document.getElementById('cccNote');

const apiBase = window.location.protocol === 'file:' ? 'http://127.0.0.1:8000' : '';

function setText(id, value) {
  const element = document.getElementById(id);
  if (element) element.textContent = value ?? 'N/A';
}

function animateNumber(element, nextValue) {
  if (!element || !nextValue) return;
  const numericValue = Number.parseFloat(String(nextValue).replace(/[^0-9.-]/g, ''));
  if (!Number.isFinite(numericValue)) {
    element.textContent = nextValue;
    return;
  }
  const startValue = Number.parseFloat(element.dataset.numericValue || '0');
  const duration = 650;
  const startTime = performance.now();
  const tick = (time) => {
    const progress = Math.min((time - startTime) / duration, 1);
    const eased = 1 - Math.pow(1 - progress, 3);
    element.textContent = `${(startValue + (numericValue - startValue) * eased).toFixed(1)}${String(nextValue).replace(/[0-9.,\-\s]/g, '')}`;
    if (progress < 1) requestAnimationFrame(tick);
    else element.textContent = nextValue;
  };
  element.dataset.numericValue = numericValue;
  requestAnimationFrame(tick);
}

function renderSignal(data) {
  const gauge = document.querySelector('.gauge');
  const signalBadge = document.querySelector('.signal');
  const verdictPill = document.querySelector('.status-pill');

  if (gauge) {
    gauge.style.background = `conic-gradient(#34d399 0 ${data.score}%, rgba(255,255,255,0.08) ${data.score}% 100%)`;
    animateNumber(gauge.querySelector('strong'), data.score);
  }
  if (signalBadge) signalBadge.textContent = data.signal;
  if (verdictPill) {
    verdictPill.textContent = data.verdict;
    verdictPill.className = `status-pill ${data.score >= 70 ? 'bullish' : 'watch'}`;
  }
}

function updateSummary(data) {
  companyName.textContent = data.company;
  aiSummary.querySelector('p').textContent = data.summary;
  assessmentText.textContent = data.assessment;
  animateNumber(document.getElementById('metricRevenue'), data.revenueGrowth);
  animateNumber(document.getElementById('metricMargin'), data.margin);
  animateNumber(document.getElementById('metricRoe'), data.roe);
  setText('metricDebt', data.debt);
    setText('metricRevenueLabel', data.growthLabel || 'Revenue growth');
    setText('metricMarginLabel', data.marginLabel || 'Operating margin');
    setText('metricDebtLabel', data.debtLabel || 'Debt');
  setText('heroRevenue', data.revenueGrowth);
  setText('heroCashFlow', data.table[4]?.[1]);
  setText('heroDebt', data.table[3]?.[1]);
  setText('companySector', data.sector);
  setText('marketCap', data.marketCap);
  setText('currentPrice', data.price);
  setText('updatedAt', new Date(data.updated).toLocaleString());
  const growth = Math.max(0, Math.min(100, Number.parseFloat(data.revenueGrowth) * 2.5 || 0));
  const margin = Math.max(0, Math.min(100, Number.parseFloat(data.margin) * 3.5 || 0));
  const roe = Math.max(0, Math.min(100, Number.parseFloat(data.roe) * 2.4 || 0));
  const leverage = Math.max(0, Math.min(100, 92 - (Number.parseFloat(data.table[3]?.[1]) || 0) * 35));
  [growth, margin, roe, leverage].forEach((value, index) => {
    const row = document.querySelectorAll('.score-row')[index];
    if (!row) return;
    row.querySelector('.bar span').style.width = `${value}%`;
    row.querySelector('strong').textContent = Math.round(value);
  });
  reasonsList.replaceChildren(...data.reasons.map((item) => {
    const listItem = document.createElement('li');
    listItem.textContent = item;
    return listItem;
  }));
  warningsList.replaceChildren(...data.warnings.map((item) => {
    const listItem = document.createElement('li');
    listItem.textContent = item;
    return listItem;
  }));
  metricsTableBody.replaceChildren(...data.table.map(([metric, value, interpretation]) => {
    const row = document.createElement('tr');
    [metric, value, interpretation].forEach((cell) => {
      const tableCell = document.createElement('td');
      tableCell.textContent = cell;
      row.appendChild(tableCell);
    });
    return row;
  }));
  chips.forEach((chip) => chip.classList.toggle('active', chip.textContent.trim().toLowerCase() === companySearch.value.trim().toLowerCase()));
  renderBenchmark(data.sectorBenchmark);
  renderHistory(data.history);
  renderConclusion(data);
  renderWorkingCapital(data.workingCapital);
}

function standingClass(standing) {
  if (standing === 'Above sector average') return 'standing-above';
  if (standing === 'Below sector average') return 'standing-below';
  if (standing === 'In line with sector') return 'standing-inline';
  return 'standing-nodata';
}

function renderBenchmark(benchmark) {
  if (!benchmark) return;
  benchmarkStanding.textContent = benchmark.overallStanding;
  benchmarkStanding.className = `status-pill ${benchmark.overallStanding.includes('Ahead') ? 'bullish' : 'watch'}`;

  const peerText = benchmark.peerCompanies.length
    ? `Peers used: ${benchmark.peerCompanies.join(', ')}`
    : 'No live peer data could be fetched for this sector right now.';
  benchmarkSource.textContent = `${benchmark.benchmarkSector} sector · ${benchmark.source}. ${peerText}.`;

  benchmarkTableBody.replaceChildren(...benchmark.rows.map((row) => {
    const tr = document.createElement('tr');
    [row.metric, row.company, row.sectorAverage].forEach((cell) => {
      const td = document.createElement('td');
      td.textContent = cell;
      tr.appendChild(td);
    });
    const standingCell = document.createElement('td');
    standingCell.textContent = row.standing;
    standingCell.className = standingClass(row.standing);
    tr.appendChild(standingCell);
    return tr;
  }));
}

function renderHistory(history) {
  const definitions = [
    ['revenueChart', history?.revenue, 'revenueTrend'],
    ['profitChart', history?.operatingProfit, 'profitTrend'],
    ['cashChart', history?.cashFlow, 'cashTrend'],
  ];
  definitions.forEach(([chartId, values, trendId]) => {
    const chart = document.getElementById(chartId);
    if (!chart || !values?.length) return;
    const numbers = values.map(Number).filter(Number.isFinite);
    if (!numbers.length) return;
    const periods = history.periods || numbers.map((_, index) => `Year ${index + 1}`);
    const maxAbs = Math.max(...numbers.map((value) => Math.abs(value)), 1);
    chart.replaceChildren(...numbers.map((value, index) => {
      const group = document.createElement('div');
      group.className = 'bar-group';
      const valueLabel = document.createElement('b');
      valueLabel.className = `bar-value ${value < 0 ? 'negative' : ''}`;
      valueLabel.textContent = value.toLocaleString('en-IN', { maximumFractionDigits: 0 });
      const bar = document.createElement('span');
      bar.className = `data-bar ${value < 0 ? 'negative' : 'positive'}`;
      bar.style.height = `${Math.max(3, Math.abs(value) / maxAbs * 43)}%`;
      bar.title = `${periods[index] || ''}: ${value.toLocaleString('en-IN')} ₹ crore`;
      const periodLabel = document.createElement('small');
      periodLabel.textContent = (periods[index] || '').replace('Mar ', "'").replace('TTM', 'TTM');
      group.append(valueLabel, bar, periodLabel);
      return group;
    }));
    const trend = document.getElementById(trendId);
    if (trend && numbers.length > 1 && numbers[0] !== 0) {
      const change = ((numbers.at(-1) / numbers[0]) - 1) * 100;
      trend.textContent = `${change >= 0 ? '+' : ''}${change.toFixed(1)}% history`;
    }
  });
}

function renderConclusion(data) {
  const positive = data.score >= 70;
  recommendationPill.textContent = data.recommendation;
  recommendationPill.className = `status-pill ${positive ? 'bullish' : 'watch'}`;
  recommendationText.textContent = data.recommendation;
  insightText.textContent = `${data.company} is rated ${data.score}/100 from live reported fundamentals. ${data.assessment} This is an academic screen, not investment advice.`;
  const renderList = (element, items) => element.replaceChildren(...(items || []).map((item) => {
    const li = document.createElement('li');
    li.textContent = item;
    return li;
  }));
  renderList(prosList, data.pros);
  renderList(consList, data.cons);
  peerIdeasList.replaceChildren(...(data.sectorBenchmark?.peerIdeas || []).map((peer) => {
    const item = document.createElement('button');
    item.className = 'peer-idea';
    item.type = 'button';
    item.title = `Analyze ${peer.symbol}`;
    const symbol = document.createElement('strong');
    symbol.textContent = peer.symbol;
    const score = document.createElement('span');
    score.textContent = `Screen score ${peer.score}/100`;
    item.append(symbol, score);
    item.addEventListener('click', () => {
      companySearch.value = peer.symbol;
      closeSuggestions();
      handleSearch(peer.symbol);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    return item;
  }));
  scoreBreakdown.replaceChildren(...(data.scoreBreakdown || []).map((component) => {
    const item = document.createElement('div');
    item.className = 'methodology-item';
    const header = document.createElement('div');
    header.className = 'methodology-header';
    const label = document.createElement('span');
    label.textContent = component.metric;
    const score = document.createElement('strong');
    score.textContent = `${component.score}/100`;
    header.append(label, score);
    const bar = document.createElement('div');
    bar.className = 'methodology-bar';
    const fill = document.createElement('span');
    fill.style.width = `${component.score}%`;
    bar.appendChild(fill);
    const weight = document.createElement('small');
    weight.textContent = component.weight;
    item.append(header, bar, weight);
    return item;
  }));
}

function renderWorkingCapital(workingCapital) {
  if (!workingCapital) return;
  setText('debtorDays', workingCapital.debtorDays);
  setText('inventoryDays', workingCapital.inventoryDays);
  setText('payableDays', workingCapital.payableDays);
  setText('cashConversionCycle', workingCapital.cashConversionCycle);
  cccStatus.textContent = workingCapital.applicable ? 'Reported by Screener' : 'Not applicable';
  cccStatus.className = `status-pill ${workingCapital.applicable ? 'bullish' : 'watch'}`;
  cccNote.textContent = workingCapital.applicable
    ? 'Source: live annual ratios reported on Screener.in. A lower CCC usually indicates faster cash recovery, though sector context matters.'
    : 'Screener does not report working-capital cycle metrics for this company. This is common for banks, insurers, and financial businesses.';
}

async function handleSearch(value, resolvedQuery) {
  const clean = value.trim();
  if (!clean) return;
  const queryValue = (resolvedQuery || clean).trim();
  searchButton.disabled = true;
  searchButton.textContent = 'Loading...';
  liveStatus.textContent = 'Fetching the latest public data from Screener.in...';
  liveStatus.className = 'live-status loading';

  try {
    const response = await fetch(`${apiBase}/api/analyze?company=${encodeURIComponent(queryValue)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Screener data could not be loaded.');
    renderSignal(data);
    updateSummary(data);
    liveStatus.textContent = `Live source: Screener.in | Updated ${new Date(data.updated).toLocaleTimeString()}`;
    liveStatus.className = 'live-status success';
  } catch (error) {
    liveStatus.textContent = error.message;
    liveStatus.className = 'live-status error';
    aiSummary.querySelector('p').textContent = error.message;
  } finally {
    searchButton.disabled = false;
    searchButton.textContent = 'Analyze';
  }
}

let suggestionResults = [];
let activeSuggestionIndex = -1;
let suggestionDebounce = null;
let suggestionRequestId = 0;

function closeSuggestions() {
  suggestionsBox.hidden = true;
  suggestionsBox.replaceChildren();
  activeSuggestionIndex = -1;
  companySearch.setAttribute('aria-expanded', 'false');
  comboWrap.setAttribute('aria-expanded', 'false');
}

function renderSuggestionState(content) {
  suggestionsBox.hidden = false;
  suggestionsBox.replaceChildren(content);
  companySearch.setAttribute('aria-expanded', 'true');
  comboWrap.setAttribute('aria-expanded', 'true');
}

function statusItem(className, text) {
  const item = document.createElement('li');
  item.className = className;
  item.textContent = text;
  return item;
}

function highlightActiveSuggestion() {
  [...suggestionsBox.children].forEach((child, index) => {
    child.classList.toggle('active', index === activeSuggestionIndex);
    child.setAttribute('aria-selected', index === activeSuggestionIndex ? 'true' : 'false');
  });
  const active = suggestionsBox.children[activeSuggestionIndex];
  if (active) active.scrollIntoView({ block: 'nearest' });
}

function selectSuggestion(match) {
  companySearch.value = match.name;
  closeSuggestions();
  chips.forEach((chip) => chip.classList.remove('active'));
  handleSearch(match.name, match.url || match.name);
}

function renderSuggestions(results) {
  suggestionResults = results;
  activeSuggestionIndex = -1;
  if (!results.length) {
    renderSuggestionState(statusItem('suggestion-empty', 'No companies found'));
    return;
  }
  const items = results.map((match) => {
    const item = document.createElement('li');
    item.className = 'suggestion';
    item.setAttribute('role', 'option');
    item.setAttribute('aria-selected', 'false');

    const name = document.createElement('div');
    name.className = 'suggestion-name';
    name.textContent = match.name;
    item.appendChild(name);

    const metaParts = [match.symbol, match.sector, match.exchange].filter(Boolean);
    if (metaParts.length) {
      const meta = document.createElement('div');
      meta.className = 'suggestion-meta';
      metaParts.forEach((part) => {
        const span = document.createElement('span');
        span.textContent = part;
        meta.appendChild(span);
      });
      item.appendChild(meta);
    }

    item.addEventListener('mousedown', (event) => {
      event.preventDefault();
      selectSuggestion(match);
    });
    return item;
  });
  suggestionsBox.replaceChildren(...items);
  suggestionsBox.hidden = false;
  companySearch.setAttribute('aria-expanded', 'true');
  comboWrap.setAttribute('aria-expanded', 'true');
}

async function fetchSuggestions(query) {
  const requestId = ++suggestionRequestId;
  renderSuggestionState(statusItem('suggestion-loading', 'Searching Screener...'));
  try {
    const response = await fetch(`${apiBase}/api/search?q=${encodeURIComponent(query)}`);
    const data = await response.json();
    if (requestId !== suggestionRequestId) return;
    if (!response.ok) throw new Error(data.detail || 'Search failed.');
    renderSuggestions(data.results || []);
  } catch (error) {
    if (requestId !== suggestionRequestId) return;
    renderSuggestionState(statusItem('suggestion-error', 'Could not search Screener right now.'));
  }
}

companySearch.addEventListener('input', () => {
  const query = companySearch.value.trim();
  clearTimeout(suggestionDebounce);
  if (query.length < 2) {
    closeSuggestions();
    return;
  }
  suggestionDebounce = setTimeout(() => fetchSuggestions(query), 300);
});

companySearch.addEventListener('keydown', (event) => {
  if (suggestionsBox.hidden) {
    if (event.key === 'Enter') handleSearch(companySearch.value);
    return;
  }
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    activeSuggestionIndex = Math.min(activeSuggestionIndex + 1, suggestionResults.length - 1);
    highlightActiveSuggestion();
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    activeSuggestionIndex = Math.max(activeSuggestionIndex - 1, 0);
    highlightActiveSuggestion();
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (activeSuggestionIndex >= 0 && suggestionResults[activeSuggestionIndex]) {
      selectSuggestion(suggestionResults[activeSuggestionIndex]);
    } else {
      closeSuggestions();
      handleSearch(companySearch.value);
    }
  } else if (event.key === 'Escape') {
    closeSuggestions();
  }
});

document.addEventListener('click', (event) => {
  if (!comboWrap.contains(event.target)) closeSuggestions();
});

searchButton.addEventListener('click', () => {
  closeSuggestions();
  handleSearch(companySearch.value);
});

chips.forEach((chip) => {
  chip.addEventListener('click', () => {
    closeSuggestions();
    chips.forEach((item) => item.classList.remove('active'));
    chip.classList.add('active');
    companySearch.value = chip.textContent.trim();
    handleSearch(chip.textContent, chip.dataset.symbol);
  });
});

handleSearch(companySearch.value);
