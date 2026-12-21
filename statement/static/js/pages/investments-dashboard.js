import * as stackedAreaChart from '../layout/elements/staked-area-chart.js';
import * as doughnutChart from '../layout/elements/doughnut-chart.js';
import { investmentChartCategories, progressionWithInvestmentColors, investmentRedGradient } from '../layout/elements/investment-chart-colors.js';
import { createInvestmentStore, stateFromUrl, stateUrl, DEFAULT_STATE } from '../data/investments-store.js?v=4';

const config = JSON.parse(document.getElementById('investment-dashboard-config').textContent);
let storage;
try { storage = window.sessionStorage; } catch { /* Memory-only mode. */ }
const store = createInvestmentStore({ userId: config.userId, apiUrl: config.apiUrl, storage });
let state = store.setState(stateFromUrl(window.location.href, store.getState()));
let dashboard = null;
let datasets = [];
let interestDatasets = [];
let activeChart = 'progression';
const chartToggle = document.getElementById('investment-chart-toggle');
const money = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const quantity = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 8 });
const smallUnitPrice = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', minimumFractionDigits: 8, maximumFractionDigits: 8 });
function destroyInvestmentChart() {
    if (window.investmentChart) {
        window.investmentChart.destroy();
        window.investmentChart = null;
    }
}

function setChartToggleMode(mode) {
    if (!chartToggle) return;

    if (mode === 'interest') {
        chartToggle.innerHTML = '<i class="fa-solid fa-chart-area"></i>';
        chartToggle.setAttribute('title', 'Evolução patrimonial');
        chartToggle.setAttribute('aria-label', 'Evolução patrimonial');
        return;
    }

    chartToggle.innerHTML = '<i class="fa-solid fa-percent"></i>';
    chartToggle.setAttribute('title', 'Ganhos');
    chartToggle.setAttribute('aria-label', 'Ganhos');
}

function yearlyTimeline(labels) {
    const year = value => String(value).match(/\d{4}/)?.[0] || String(value);
    return {
        afterBuildTicks: axis => {
            const seen = new Set();
            axis.ticks = axis.ticks.filter(tick => {
                const label = year(labels[tick.value]);
                if (seen.has(label)) return false;
                seen.add(label);
                return true;
            });
        },
        ticks: {
            autoSkip: true,
            maxTicksLimit: 10,
            minRotation: 0,
            maxRotation: 0,
            callback: value => year(labels[value]),
        },
    };
}

function drawProgressionChart() {
    destroyInvestmentChart();
    activeChart = 'progression';
    if (chartToggle) chartToggle.hidden = false;
    setChartToggleMode('progression');

    const investedDatasets = progressionWithInvestmentColors(datasets);
    if (!investedDatasets.length || !investedDatasets[0].names.length) return;

    const note = document.getElementById('investment-chart-note');
    const labels = investedDatasets[0].names;
    for (let i = labels.length - 1; note && i >= 0; i--) {
        const adjustment = investedDatasets.reduce((total, dataset) => total + Number(dataset.valuation_adjustments?.[i] || 0), 0);
        if (Math.abs(adjustment) < 0.005) continue;
        note.textContent = `Em ${labels[i]}, a avaliação/reconciliação ajustou o patrimônio em ${money.format(adjustment)}. Esse ajuste não é um novo aporte nem lucro realizado. Os pontos anteriores seguem os lançamentos históricos disponíveis.`;
        note.hidden = false;
        break;
    }

    window.investmentChart = stackedAreaChart.drawStackedAreaChart(
        investedDatasets,
        'Evolução Patrimonial',
        { maintainAspectRatio: false, yMin: 0, xScale: yearlyTimeline(investedDatasets[0].names) }
    );
}

function drawInterestChart() {
    destroyInvestmentChart();
    activeChart = 'interest';
    if (chartToggle) chartToggle.hidden = false;
    setChartToggleMode('interest');

    if (!interestDatasets.length || !interestDatasets[0].names.length) return;

    const canvas = document.getElementById('line-chart');
    const formatter = new Intl.NumberFormat('pt-BR', {
        style: 'currency',
        currency: 'BRL',
    });

    window.investmentChart = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
            labels: interestDatasets[0].names,
            datasets: interestDatasets.map((dataset) => ({
                label: dataset.label,
                data: dataset.values,
                borderColor: dataset.color,
                backgroundColor: dataset.color.replace('1)', '0.16)'),
                borderWidth: 2,
                pointRadius: 4,
                tension: 0.2,
                fill: dataset.label === 'Resultado',
            })),
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: yearlyTimeline(interestDatasets[0].names),
                y: {
                    ticks: {
                        callback: (value) => formatter.format(value),
                    },
                },
            },
            plugins: {
                legend: {
                    display: true,
                },
                title: {
                    display: true,
                    text: 'Ganhos',
                    font: {
                        size: 18,
                        family: 'Ubuntu',
                    },
                    color: 'rgba(204,204,204,1)',
                },
                tooltip: {
                    callbacks: {
                        label: (context) => `${context.dataset.label}: ${formatter.format(context.parsed.y)}`,
                    },
                },
            },
            animation: {
                duration: 200,
            },
        },
    });
}

function getAllocationData() {
    const positions = dashboard.positions.filter(position => position.status === 'active' && Number(position.value) > 0);
    const supportedTypes = investmentChartCategories.filter(type => !['currency', 'other'].includes(type.code));
    const typeMap = new Map();
    for (const position of positions) {
        const metadata = supportedTypes.find(type => type.code === position.asset_type);
        if (metadata && !typeMap.has(position.asset_type)) {
            typeMap.set(position.asset_type, { ...metadata, label: position.asset_type_label });
        }
    }
    const types = supportedTypes.filter(type => typeMap.has(type.code)).map(type => typeMap.get(type.code));
    const selectedType = types.find(type => type.code === state.assetType);
    const typedPositions = selectedType
        ? positions.filter(position => position.asset_type === selectedType.code)
        : [];
    const selectedAsset = state.assetId
        ? typedPositions.find(position => String(position.asset_id) === state.assetId)
        : null;
    let entries;
    if (selectedAsset) {
        entries = typedPositions.filter(position => String(position.asset_id) === state.assetId);
    } else if (selectedType) {
        entries = aggregatePositionsByAsset(typedPositions);
    } else {
        entries = types.map(type => ({
            label: type.label,
            value: positions.filter(position => position.asset_type === type.code)
                .reduce((sum, position) => sum + Number(position.value), 0),
        }));
    }
    const labels = entries.map(entry => selectedAsset?.asset_type === 'fixed_income' && entry.start_date
        ? new Intl.DateTimeFormat('pt-BR', {
            day: '2-digit', month: '2-digit', year: '2-digit', timeZone: 'UTC',
        }).format(new Date(`${entry.start_date}T12:00:00Z`))
        : entry.label);
    const values = entries.map(entry => Math.max(0, Number(entry.value) || 0));
    const colors = selectedType
        ? entries.map((entry, index) => investmentRedGradient(index, entries.length))
        : types.map(type => type.color);
    const total = values.reduce((sum, value) => sum + value, 0);
    return { types, selectedType, selectedAsset, entries, labels, values, colors, total };
}

function aggregatePositionsByAsset(positions) {
    const assets = new Map();
    for (const position of positions) {
        const key = String(position.asset_id);
        if (!assets.has(key)) assets.set(key, {
            asset_id: position.asset_id,
            label: position.asset,
            value: 0,
        });
        assets.get(key).value += Number(position.value);
    }
    return [...assets.values()].sort((left, right) => left.label.localeCompare(right.label, 'pt-BR'));
}

function drawDistributionChart(data) {
    destroyInvestmentChart();
    activeChart = 'distribution';
    if (chartToggle) chartToggle.hidden = true;

    const canvas = document.getElementById('line-chart');
    if (!canvas) return;
    const currency = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
    const percentage = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
    const chartContext = data.selectedAsset?.asset || data.selectedType.label;
    canvas.setAttribute('aria-label', `Distribuição do patrimônio em ${chartContext}: ${data.labels.map((label, index) => `${label}: ${currency.format(data.values[index])}`).join('; ')}`);

    window.investmentChart = new Chart(canvas.getContext('2d'), {
        type: 'bar',
        data: {
            labels: data.labels,
            datasets: [{
                label: 'Valor da posição',
                data: data.values,
                backgroundColor: data.colors,
                borderColor: data.colors,
                borderWidth: 1,
                borderRadius: 3,
                maxBarThickness: 72,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: { ticks: { maxRotation: 45, minRotation: 0 } },
                y: {
                    min: 0,
                    ticks: { callback: value => currency.format(value) },
                },
            },
            plugins: {
                legend: { display: false },
                title: {
                    display: true,
                    text: `Distribuição do patrimônio — ${chartContext}`,
                    font: { size: 18, family: 'Ubuntu' },
                    color: 'rgba(204,204,204,1)',
                },
                tooltip: {
                    callbacks: {
                        label: context => `${currency.format(context.parsed.y)} (${percentage.format(data.total ? context.parsed.y / data.total * 100 : 0)}%)`,
                    },
                },
            },
            onClick: (event, elements) => {
                const entry = elements.length ? data.entries[elements[0].index] : null;
                if (!entry) return;
                if (data.selectedAsset) window.location.assign(entry.url);
                else changeState({ assetId: String(entry.asset_id) });
            },
            onHover: (event, elements, chart) => {
                chart.canvas.style.cursor = elements.length ? 'pointer' : 'default';
            },
            animation: { duration: 200 },
        },
    });
}

function drawAllocationChart(data) {
    const canvas = document.getElementById('investment-allocation-chart');
    if (!canvas) return;
    const { types, selectedType, selectedAsset, entries, labels, values, colors, total } = data;
    if (window.investmentAllocationChart) {
        window.investmentAllocationChart.destroy();
        window.investmentAllocationChart = null;
    }
    document.getElementById('investment-allocation-container').hidden = !total;
    document.getElementById('investment-allocation-empty').hidden = !!total;
    if (!total) {
        document.getElementById('investment-allocation-container').hidden = true;
        const empty = document.getElementById('investment-allocation-empty');
        empty.textContent = selectedType
            ? 'Nenhum investimento com valor positivo nesta categoria.'
            : 'Sem saldo em renda fixa, renda variável ou cripto.';
        empty.hidden = false;
        return;
    }

    const currency = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
    const percentage = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
    canvas.setAttribute('aria-label', labels.map((label, index) =>
        `${label}: ${currency.format(values[index])}, ${percentage.format(values[index] / total * 100)}%`
    ).join('; '));

    window.investmentAllocationChart = doughnutChart.drawDoughnutChart(
        {
            names: labels,
            values,
            colors,
        },
        selectedAsset?.asset || selectedType?.label || 'Distribuição',
        null,
        {
            canvasId: 'investment-allocation-chart',
            maintainAspectRatio: false,
            onSliceClick: index => {
                if (selectedType) {
                    const entry = entries[index];
                    if (!entry) return;
                    if (selectedAsset) window.location.assign(entry.url);
                    else changeState({ assetId: String(entry.asset_id) });
                    return;
                }
                if (!types[index] || !values[index]) return;
                changeState({ assetType: types[index].code });
            },
            onHover: (event, elements, chart) => {
                chart.canvas.style.cursor = elements.length ? 'pointer' : 'default';
            },
            tooltip: {
                callbacks: {
                    label: context => `${context.label}: ${currency.format(context.parsed)} (${percentage.format(context.parsed / total * 100)}%)`,
                },
            },
        }
    );
}


function cell(row, text) {
    const td = document.createElement('td');
    td.textContent = text;
    row.appendChild(td);
    return td;
}

function positionTable(entries, category) {
    const fixedIncome = category.code === 'fixed_income';
    const unitMetrics = category.code === 'variable_income'
        && !entries.some(entry => entry.is_portfolio);
    const columns = fixedIncome
        ? ['Aplicação', 'Vencimento', 'Taxa', 'Saldo atual', 'Avaliação manual']
        : ['Investimento', 'Broker', ...(unitMetrics ? ['Quantidade', 'Preço médio'] : []), 'Valor', 'Fonte / data'];
    const scroll = document.createElement('div');
    scroll.className = 'investment-table-scroll';
    const table = document.createElement('table');
    table.className = fixedIncome ? 'table investment-fixed-income-table' : 'table';
    const head = document.createElement('thead');
    const heading = document.createElement('tr');
    for (const column of columns) {
        const th = document.createElement('th');
        th.scope = 'col';
        th.textContent = column;
        heading.appendChild(th);
    }
    head.appendChild(heading);
    table.appendChild(head);
    const body = document.createElement('tbody');
    const orderedEntries = [...entries].sort((left, right) => fixedIncome
        ? String(right.start_date || '').localeCompare(String(left.start_date || ''))
        : left.label.localeCompare(right.label, 'pt-BR'));
    const formatDate = value => value
        ? new Intl.DateTimeFormat('pt-BR', { timeZone: 'UTC' }).format(new Date(`${String(value).slice(0, 10)}T12:00:00Z`))
        : '—';
    for (const position of orderedEntries) {
        const row = document.createElement('tr');
        const link = document.createElement('a');
        link.href = position.url;
        link.textContent = fixedIncome ? formatDate(position.start_date) : position.label + (position.lot_count > 1 ? ` (${position.lot_count} lotes)` : '');
        if (fixedIncome) {
            link.title = position.label;
            link.setAttribute('aria-label', `Abrir aplicação: ${position.label}`);
        }
        cell(row, '').appendChild(link);
        const valuation = position.valuation;
        const referenceDate = valuation?.date
            ? String(valuation.date).slice(0, 10).split('-').reverse().join('/')
            : '';
        if (fixedIncome) {
            cell(row, formatDate(position.due_date));
            const rate = Number(position.rate);
            const rateLabel = position.rate && Number.isFinite(rate)
                ? `${new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 4 }).format(rate)}%${position.rate_type ? ` ${position.rate_type}` : ''}`
                : '—';
            cell(row, rateLabel);
            cell(row, money.format(Number(position.value)));
            const valuationCell = cell(row, '');
            const valuationStatus = document.createElement('span');
            const manuallyValued = valuation?.source === 'Avaliação manual';
            valuationStatus.className = `investment-valuation-status ${manuallyValued ? 'is-done' : 'is-missing'}`;
            valuationStatus.textContent = manuallyValued ? '✓' : '—';
            valuationStatus.title = manuallyValued
                ? `Avaliação manual registrada${referenceDate ? ` em ${referenceDate}` : ''}`
                : 'Nenhuma avaliação manual registrada';
            valuationStatus.setAttribute('aria-label', valuationStatus.title);
            valuationCell.appendChild(valuationStatus);
        } else {
            cell(row, position.broker);
            if (unitMetrics) {
                cell(row, quantity.format(Number(position.quantity)));
                const price = Number(position.average_purchase_price);
                cell(row, position.average_purchase_price === null ? '—' : (price < 0.01 ? smallUnitPrice : money).format(price));
            }
            cell(row, money.format(Number(position.value)));
            const valuationLabel = valuation?.status === 'valuation_missing'
                ? 'Avaliação pendente'
                : [valuation?.source, referenceDate].filter(Boolean).join(' · ') || '—';
            cell(row, valuationLabel);
        }
        body.appendChild(row);
    }
    table.appendChild(body);
    scroll.appendChild(table);
    return scroll;
}

function positionCategoriesFor(positions) {
    const supportedTypes = investmentChartCategories.filter(type => !['currency', 'other'].includes(type.code));
    const categoriesByType = new Map();
    for (const position of positions) {
        const type = supportedTypes.find(item => item.code === position.asset_type);
        if (type && !categoriesByType.has(type.code)) {
            categoriesByType.set(type.code, { code: type.code, label: position.asset_type_label });
        }
    }
    return supportedTypes.filter(type => categoriesByType.has(type.code)).map(type => categoriesByType.get(type.code));
}

function renderPositionGroups(positions, categories) {
    const container = document.getElementById('investment-positions-body');
    container.replaceChildren();
    for (const category of categories) {
        const entries = positions.filter(position => position.asset_type === category.code);
        if (!entries.length) continue;
        const details = document.createElement('details');
        details.className = 'investment-position-group';
        details.dataset.assetType = category.code;
        details.open = state.openPositionTypes.includes(category.code)
            || entries.some(position => state.openPositionTypes.includes(position.asset_type));
        const summary = document.createElement('summary');
        const label = document.createElement('span');
        label.className = 'investment-position-group-label';
        label.textContent = category.label;
        summary.appendChild(label);
        const total = document.createElement('strong');
        total.textContent = money.format(entries.reduce((sum, position) => sum + Number(position.value), 0));
        summary.appendChild(total);
        details.appendChild(summary);

        const assets = new Map();
        for (const position of entries) {
            const key = String(position.asset_id);
            if (!assets.has(key)) assets.set(key, []);
            assets.get(key).push(position);
        }
        for (const [assetId, assetEntries] of [...assets].sort((left, right) =>
            left[1][0].asset.localeCompare(right[1][0].asset, 'pt-BR'))) {
            const subgroup = document.createElement('details');
            subgroup.className = 'investment-position-group investment-position-subgroup';
            subgroup.open = state.assetId === assetId;
            const subgroupSummary = document.createElement('summary');
            const subgroupLabel = document.createElement('span');
            subgroupLabel.className = 'investment-position-group-label';
            subgroupLabel.textContent = assetEntries[0].asset;
            subgroupSummary.appendChild(subgroupLabel);
            const brokerNames = [...new Set(assetEntries.map(position => position.broker).filter(Boolean))];
            const subgroupMeta = document.createElement('span');
            subgroupMeta.className = 'investment-position-subgroup-meta';
            subgroupMeta.textContent = `${assetEntries.length} ${assetEntries.length === 1 ? 'investimento' : 'investimentos'}${brokerNames.length ? ` · ${brokerNames.join(', ')}` : ''}`;
            subgroupSummary.appendChild(subgroupMeta);
            const subgroupTotal = document.createElement('strong');
            subgroupTotal.textContent = money.format(assetEntries.reduce((sum, position) => sum + Number(position.value), 0));
            subgroupSummary.appendChild(subgroupTotal);
            subgroup.appendChild(subgroupSummary);
            subgroup.appendChild(positionTable(assetEntries, category));
            details.appendChild(subgroup);
        }
        details.addEventListener('toggle', () => {
            // Ignore queued events from elements replaced by a refresh/filter.
            if (!container.contains(details)) return;
            const open = new Set(state.openPositionTypes);
            const key = category.code;
            if (open.has(key) === details.open) return;
            if (details.open) {
                open.add(key);
            } else {
                open.delete(key);
                open.delete(category.code);
            }
            state = store.setState({ ...state, openPositionTypes: [...open] });
            syncUrl(true);
        });
        container.appendChild(details);
    }
    if (!positions.length) {
        const empty = document.createElement('p');
        empty.textContent = 'Nenhum investimento nesta seleção.';
        container.appendChild(empty);
    }
}

function renderTables() {
    const positions = dashboard.positions.filter(position => state.showAllPositions || position.status === 'active');
    const categories = positionCategoriesFor(positions);
    renderPositionGroups(positions, categories);
    const brokers = document.getElementById('investment-brokers-body');
    brokers.replaceChildren();
    for (const broker of dashboard.brokers.filter(item => state.showAllBrokers || Number(item.value) > 0)) {
        const row = document.createElement('tr');
        cell(row, broker.label);
        cell(row, money.format(Number(broker.value)));
        brokers.appendChild(row);
    }
    if (!brokers.children.length) {
        const row = document.createElement('tr');
        cell(row, state.showAllBrokers ? 'Nenhum broker cadastrado.' : 'Nenhum broker com valor maior que zero.').colSpan = 2;
        brokers.appendChild(row);
    }
    document.getElementById('investment-positions-title').textContent = 'Posições';
    document.getElementById('investment-positions-toggle').textContent = state.showAllPositions ? 'Somente ativos' : 'Ver todos';
    document.getElementById('investment-brokers-toggle').textContent = state.showAllBrokers ? 'Valor > 0' : 'Ver todos';
    document.getElementById('investment-overview').hidden = !state.assetType;
    const selectedCategory = categories.find(category => category.code === state.assetType);
    document.getElementById('investment-overview').textContent = state.assetId
        ? `← ${selectedCategory?.label || 'Categoria'}`
        : '← Visão geral';
}

function renderMetrics() {
    const coverageNote = document.getElementById('investment-source-note');
    if (coverageNote) {
        const pending = dashboard.source_coverage?.unmapped_positions || [];
        coverageNote.hidden = !pending.length;
        const brl = pending.filter(position => position.currency === 'BRL')
            .reduce((sum, position) => sum + Number(position.value), 0);
        coverageNote.textContent = pending.length
            ? `Patrimônio incompleto: ${pending.length} posição(ões) ativa(s) recebida(s) da Pluggy ainda sem vínculo${brl > 0 ? `, somando ${money.format(brl)} em BRL` : ''}. Esses valores não estão incluídos no total nem no gráfico. Confira em Conciliar movimentações; reinvestimentos pendentes podem aparecer como queda.`
            : '';
    }
    const totals = dashboard.totals;
    document.getElementById('investment-total').textContent = money.format(Number(totals.total));
    const result = Number(totals.net_income);
    const resultValue = document.getElementById('investment-result');
    resultValue.textContent = money.format(result);
    resultValue.classList.toggle('green', result > 0);
    resultValue.classList.toggle('red', result < 0);
    document.getElementById('investment-result-label').textContent = result > 0 ? 'Lucro' : result < 0 ? 'Prejuízo' : 'Resultado';
    document.getElementById('investment-available').textContent = money.format(Number(totals.available_to_invest));
    document.getElementById('investment-available-card').classList.toggle('investment-card-available-positive', Number(totals.available_to_invest) > 0);
    document.getElementById('investment-create-wallet').hidden = dashboard.has_default_wallet;
}

function renderCharts() {
    const note = document.getElementById('investment-chart-note');
    if (note) { note.hidden = true; note.textContent = ''; }
    const allocation = getAllocationData();
    drawAllocationChart(allocation);
    if (state.assetType) drawDistributionChart(allocation);
    else if (state.chartMode === 'interest') drawInterestChart();
    else drawProgressionChart();
}

function syncUrl(replace = false) {
    const url = stateUrl(window.location.href, state);
    const historyState = { ...window.history.state, investmentDashboard: state };
    window.history[replace ? 'replaceState' : 'pushState'](historyState, '', url);
    document.getElementById('investment-overview').href = stateUrl(url, state.assetId
        ? { ...state, assetId: '' }
        : { ...state, assetType: '', assetId: '' });
    document.getElementById('investment-positions-toggle').href = stateUrl(url, { ...state, showAllPositions: !state.showAllPositions });
    document.getElementById('investment-brokers-toggle').href = stateUrl(url, { ...state, showAllBrokers: !state.showAllBrokers });
}

function changeState(change, push = true) {
    const previous = state;
    const next = { ...state, ...change };
    if (push && change.assetType) {
        next.openPositionTypes = [change.assetType];
        next.assetId = '';
    }
    state = store.setState(next);
    if (push) syncUrl();
    else syncUrl(true);
    if (!dashboard) return;
    renderTables();
    if (previous.assetType !== state.assetType || previous.assetId !== state.assetId
        || previous.chartMode !== state.chartMode) renderCharts();
}

function message(text, error = false) {
    const element = document.getElementById('investment-load-status');
    element.textContent = text;
    element.hidden = !text;
    element.setAttribute('role', error ? 'alert' : 'status');
}

let refreshing = false;
async function refresh(force = false) {
    if (refreshing) return;
    refreshing = true;
    document.getElementById('investment-refresh').disabled = true;
    message(dashboard ? 'Atualizando investimentos…' : 'Carregando investimentos…');
    try {
        dashboard = await store.load({ force });
        datasets = dashboard.progression_datasets;
        interestDatasets = dashboard.interest_datasets;
        renderMetrics();
        renderTables();
        renderCharts();
        if (dashboard.totals.confirmed_net_income !== undefined) {
            const result = document.getElementById('investment-confirmed-result');
            if (result) result.textContent = `Realizado confirmado (parcial): ${money.format(Number(dashboard.totals.confirmed_net_income))}. ${dashboard.reconciliation_pending} eventos pendentes. O resultado e o gráfico legados ainda incluem valores em revisão.`;
        }
        message('');
    } catch (error) {
        if (error.auth) {
            dashboard = null;
            destroyInvestmentChart();
            window.investmentAllocationChart?.destroy();
            window.investmentAllocationChart = null;
            for (const id of ['investment-total', 'investment-result', 'investment-available']) document.getElementById(id).textContent = '—';
            document.getElementById('investment-positions-body').replaceChildren();
            document.getElementById('investment-brokers-body').replaceChildren();
        }
        message(`${error.message}${dashboard ? ' Os valores exibidos são da última atualização.' : ''}`, true);
    } finally {
        refreshing = false;
        document.getElementById('investment-refresh').disabled = false;
    }
}

function overview(event) {
    event?.preventDefault();
    if (state.assetId) changeState({ assetId: '' });
    else changeState({ assetType: '', assetId: '', openPositionTypes: [] });
}

document.getElementById('investment-overview').addEventListener('click', overview);
document.getElementById('investment-positions-toggle').addEventListener('click', event => {
    event.preventDefault();
    changeState({ showAllPositions: !state.showAllPositions });
});
document.getElementById('investment-brokers-toggle').addEventListener('click', event => {
    event.preventDefault();
    changeState({ showAllBrokers: !state.showAllBrokers });
});
chartToggle.addEventListener('click', () => {
    if (!state.assetType) changeState({ chartMode: state.chartMode === 'interest' ? 'progression' : 'interest' });
});
chartToggle.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); chartToggle.click(); }
});
for (const [container, getChart] of [
    [document.getElementById('line-chart').parentElement, () => window.investmentChart],
    [document.getElementById('investment-allocation-container'), () => window.investmentAllocationChart],
]) {
    container.addEventListener('click', event => {
        if ((!state.assetType && !state.openPositionTypes.length) || event.target.closest?.('a, button, [role="button"]')) return;
        const chart = getChart();
        if (chart && event.target === chart.canvas && chart.getElementsAtEventForMode(event, 'nearest', { intersect: true }, true).length) return;
        overview();
    });
}
window.addEventListener('popstate', event => {
    changeState(event.state?.investmentDashboard || stateFromUrl(window.location.href, DEFAULT_STATE), false);
});
async function syncPluggy() {
    const button = document.getElementById('investment-refresh');
    if (button.disabled) return;
    button.disabled = true;
    message('Consultando investimentos na Pluggy…');
    try {
        const token = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
        const response = await fetch(config.syncUrl, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token || '' },
            body: JSON.stringify({}),
        });
        if (!(response.headers.get('content-type') || '').includes('application/json')) {
            throw new Error('Sessão expirada ou consulta indisponível. Entre novamente.');
        }
        const result = await response.json();
        if (response.status === 401 || response.status === 403) {
            store.clear();
            await refresh(true);
            return;
        }
        if (!response.ok) throw new Error(result.detail || 'Não foi possível sincronizar.');
        store.invalidate();
        await refresh(true);
        message(`${result.checked} posições conferidas; ${result.updated} atualizadas; ${result.pending} pendentes de vínculo. ${result.valuation_policy === 'institution' ? 'As avaliações independentes foram preservadas. ' : ''}${result.history_job_id ? 'As movimentações estão sendo processadas em segundo plano. ' : ''}Referência da conexão: ${result.source_updated_at ? new Date(result.source_updated_at).toLocaleString('pt-BR') : 'não informada'}.`);
    } catch (error) {
        message(`${error.message} Os valores exibidos são da última atualização.`, true);
    } finally { button.disabled = false; }
}
document.getElementById('investment-refresh').addEventListener('click', syncPluggy);
let refreshTimer;
window.addEventListener('investments:changed', event => {
    if (!store.invalidate(event.detail?.revision)) return;
    clearTimeout(refreshTimer);
    if (document.visibilityState !== 'hidden') refreshTimer = setTimeout(() => refresh(), 150);
});
function refreshIfNeeded() {
    if (document.visibilityState !== 'hidden' && !store.isFresh()) refresh();
}
document.addEventListener('visibilitychange', refreshIfNeeded);
window.addEventListener('pageshow', refreshIfNeeded);
syncUrl(true);
const existing = store.peek();
if (existing) {
    dashboard = existing;
    datasets = dashboard.progression_datasets;
    interestDatasets = dashboard.interest_datasets;
    renderMetrics(); renderTables(); renderCharts();
}
if (!store.isFresh()) refresh();
else message('');
