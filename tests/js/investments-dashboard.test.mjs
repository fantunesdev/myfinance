import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const source = await readFile(new URL('../../statement/static/js/pages/investments-dashboard.js', import.meta.url), 'utf8');
const storeSource = await readFile(new URL('../../statement/static/js/data/investments-store.js', import.meta.url), 'utf8');
const storeModule = await import(`data:text/javascript,${encodeURIComponent(storeSource)}`);
const paletteSource = await readFile(new URL('../../statement/static/js/layout/elements/investment-chart-colors.js', import.meta.url), 'utf8');
const paletteModule = await import(`data:text/javascript,${encodeURIComponent(paletteSource)}`);
const tick = () => new Promise(resolve => setImmediate(resolve));
class Element {
    constructor(tag = 'div') { this.tagName = tag.toUpperCase(); this.dataset = {}; this.children = []; this.events = {}; this.style = {}; this.attributes = {}; this.classes = new Set(); this.classList = { toggle: (name, value) => value ? this.classes.add(name) : this.classes.delete(name) }; }
    addEventListener(name, handler) { (this.events[name] ||= []).push(handler); }
    emit(name, event = {}) { for (const fn of this.events[name] || []) fn({ preventDefault() {}, target: this, ...event }); }
    appendChild(child) { this.children.push(child); child.parentElement = this; return child; }
    contains(element) { return element === this || this.children.some(child => child.contains(element)); }
    replaceChildren(...children) { this.children = children; }
    setAttribute(key, value) { this.attributes[key] = value; }
    getContext() { return { canvas: this }; }
    closest() { return null; }
}
const snapshot = revision => ({ schema_version: 4, user_id: 1, revision, has_default_wallet: true,
    totals: { total: '2000', net_income: '-10', available_to_invest: '100' },
    positions: [
        ['CDB', 'fixed_income', '1000'], ['Ação', 'variable_income', '400'],
        ['Encerrado', 'fixed_income', '0'], ['Caixa', 'currency', '100'],
        ['Bitcoin', 'crypto', '200'], ['Ethereum', 'crypto', '300'],
    ].map(([label, asset_type, value], i) => ({ id: i + 1, label, asset_id: i + 1, asset: label, asset_type, status: label === 'Encerrado' ? 'closed' : 'active', value, quantity: '1', average_purchase_price: asset_type === 'variable_income' ? '21.82' : asset_type === 'crypto' ? '25000.25' : null, broker: label === 'Ethereum' ? 'Outro broker' : 'Broker', asset_type_label: asset_type, url: `/investimentos/${i + 1}/` })),
    brokers: [{ label: 'Ativo', value: '2000' }, { label: 'Inativo', value: '0' }],
    progression_datasets: [{ label: 'Patrimônio', color: 'rgba(139, 0, 0, 1)', names: ['2026-01-01'], values: [1500] }],
    interest_datasets: [{ label: 'Resultado', color: 'rgba(139, 0, 0, 1)', names: ['2026-01-01'], values: [-10] }],
});
function browser(storage = new Map(), transform = data => data) {
    const elements = new Map();
    const get = id => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
    get('investment-dashboard-config').textContent = JSON.stringify({ userId: 1, apiUrl: '/api/investments/dashboard/', syncUrl: '/investimentos/sincronizar-pluggy/' });
    get('line-chart').parentElement = new Element();
    const document = new Element(); document.querySelector = () => ({ value: 'csrf-test' }); document.getElementById = get; document.createElement = tag => new Element(tag); document.visibilityState = 'visible';
    const window = new Element(); window.location = { href: 'https://test/investimentos/', assign() { throw Error('unexpected navigation'); } };
    window.sessionStorage = { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key) };
    window.history = { state: null, pushState(state, _, url) { this.state = state; window.location.href = String(url); }, replaceState(state, _, url) { this.state = state; window.location.href = String(url); } };
    class Chart {
        constructor(context, config) { this.canvas = context.canvas; this.config = config; }
        destroy() { this.destroyed = true; }
        getElementsAtEventForMode() { return []; }
    }
    let calls = 0, revision = 'a', status = 200;
    const fetcher = async () => { calls++; return { status, ok: status === 200, headers: { get: key => key === 'content-type' ? 'application/json' : revision }, json: async () => transform(snapshot(revision)) }; };
    const syncRequests = [];
    const context = vm.createContext({ window, document, Chart, URL, Intl, console, clearTimeout, setTimeout,
        fetch: async (url, options) => { syncRequests.push({ url, options }); return { status, ok: status === 200, headers: { get: () => 'application/json' }, json: async () => ({ checked: 40, updated: 1, pending: 0, source_updated_at: '2026-11-11T14:00:00Z' }) }; },
        ...storeModule, ...paletteModule,
        createInvestmentStore: options => storeModule.createInvestmentStore({ ...options, fetcher }),
        stackedAreaChart: { drawStackedAreaChart: data => new Chart(get('line-chart').getContext(), { type: 'line', data: { datasets: data } }) },
        doughnutChart: { drawDoughnutChart: (data, label, ignored, options) => {
            const chart = new Chart(get(options.canvasId).getContext(), { type: 'doughnut', data });
            chart.select = options.onSliceClick; return chart;
        } },
    });
    vm.runInContext(source.replace(/^import .*;\n/gm, ''), context);
    return { get, window, document, storage, syncRequests, calls: () => calls, change: (next, code = 200) => { revision = next; status = code; } };
}

function descendants(element, tag) {
    return element.children.flatMap(child => [ ...(child.tagName === tag ? [child] : []), ...descendants(child, tag) ]);
}
const groups = page => page.get('investment-positions-body').children.filter(element => element.tagName === 'DETAILS');
const group = (page, type) => groups(page).find(element => element.dataset.assetType === type);
const rows = page => descendants(page.get('investment-positions-body'), 'TBODY').flatMap(body => body.children);
const asMoney = value => value.replace(/\s/g, ' ');
function toggle(element, open) { element.open = open; element.emit('toggle'); }

test('positions group by asset with totals and category-specific columns', async () => {
    const page = browser(); await tick();
    assert.equal(page.calls(), 1);
    assert.equal(groups(page).length, 5);
    assert.equal(rows(page).length, 5);
    assert.equal(page.get('investment-brokers-body').children.length, 1);
    const fixed = group(page, 'fixed_income');
    assert.equal(fixed.children[0].children.length, 2);
    assert.equal(fixed.children[0].children[0].textContent, 'CDB');
    assert.equal(asMoney(fixed.children[0].children[1].textContent), 'R$ 1.000,00');
    assert.deepEqual(descendants(fixed, 'TH').map(th => th.textContent), ['Investimento', 'Broker', 'Valor', 'Fonte / data']);
    const variable = group(page, 'variable_income');
    assert.equal(descendants(variable, 'TBODY')[0].children[0].children.length, 6);
    assert.equal(asMoney(descendants(variable, 'TBODY')[0].children[0].children[3].textContent), 'R$ 21,82');
    const crypto = group(page, 'crypto');
    assert.equal(asMoney(crypto.children[0].children[1].textContent), 'R$ 200,00');
    assert.equal(descendants(crypto, 'TBODY')[0].children.length, 1);
    assert.equal(descendants(crypto, 'DETAILS').length, 0);
    assert.equal(groups(page).every(element => !element.open), true);
});

test('chart selection opens only its accordion while every type stays visible', async () => {
    const page = browser(); await tick();
    toggle(group(page, 'crypto'), true);
    toggle(group(page, 'currency'), true);
    page.window.investmentAllocationChart.select(0);
    assert.equal(page.window.investmentChart.config.type, 'bar');
    assert.equal(groups(page).length, 5);
    assert.equal(group(page, 'fixed_income').open, true);
    assert.equal(group(page, 'crypto').open, false);
    assert.equal(group(page, 'currency').open, false);
    assert.equal(rows(page).length, 5);
    assert.equal(page.get('investment-positions-title').textContent, 'Posições');
    assert.match(page.window.location.href, /asset_type=fixed_income/);
    page.get('investment-positions-toggle').emit('click');
    page.get('investment-brokers-toggle').emit('click');
    assert.equal(rows(page).length, 6);
    assert.equal(group(page, 'fixed_income').open, true);
    assert.equal(page.get('investment-brokers-body').children.length, 2);
    page.get('line-chart').parentElement.emit('click');
    assert.equal(page.window.investmentChart.config.type, 'line');
    assert.equal(groups(page).length, 6);
    assert.equal(groups(page).every(element => !element.open), true);
    assert.equal(new URL(page.window.location.href).searchParams.has('asset_type'), false);
    page.window.investmentAllocationChart.select(2);
    assert.equal(groups(page).length, 6);
    assert.equal(group(page, 'crypto').open, true);
    assert.equal(group(page, 'fixed_income').open, false);
    assert.equal(rows(page).length, 6);
    page.window.emit('popstate', { state: { investmentDashboard: { assetType: 'variable_income', showAllPositions: true, showAllBrokers: true, openPositionTypes: ['variable_income'] } } });
    assert.equal(rows(page).length, 6);
    assert.equal(group(page, 'variable_income').open, true);
    assert.equal(group(page, 'crypto').open, false);
    assert.equal(page.calls(), 1);
    const returnVisit = browser(page.storage); await tick();
    assert.equal(returnVisit.calls(), 0);
    assert.equal(groups(returnVisit).length, 6);
    assert.equal(group(returnVisit, 'variable_income').open, true);
    assert.equal(returnVisit.window.investmentChart.config.type, 'bar');
});

test('free areas of either chart collapse groups and restore the overview without requests', async () => {
    const page = browser(); await tick();
    toggle(group(page, 'fixed_income'), true);
    page.get('investment-allocation-container').emit('click');
    assert.equal(groups(page).every(element => !element.open), true);
    page.window.investmentAllocationChart.select(2);
    const chart = page.window.investmentChart;
    chart.getElementsAtEventForMode = () => [{ index: 0 }];
    page.get('line-chart').parentElement.emit('click', { target: page.get('line-chart') });
    assert.equal(group(page, 'crypto').open, true);
    assert.equal(page.window.investmentChart.config.type, 'bar');
    chart.getElementsAtEventForMode = () => [];
    page.get('line-chart').parentElement.emit('click', { target: page.get('line-chart') });
    assert.equal(groups(page).every(element => !element.open), true);
    assert.equal(page.window.investmentChart.config.type, 'line');
    page.window.investmentAllocationChart.select(0);
    page.get('investment-allocation-container').emit('click');
    assert.equal(groups(page).every(element => !element.open), true);
    assert.equal(page.window.investmentChart.config.type, 'line');
    assert.equal(page.calls(), 1);
});

test('multiple accordions retain their state through filters and navigation', async () => {
    const page = browser(); await tick();
    const fixed = group(page, 'fixed_income');
    toggle(fixed, true);
    toggle(group(page, 'crypto'), true);
    assert.equal(group(page, 'crypto').open, true);
    assert.equal(fixed.open, true);
    toggle(fixed, false);
    page.get('investment-positions-toggle').emit('click');
    assert.equal(group(page, 'crypto').open, true);
    assert.equal(group(page, 'fixed_income').open, false);
    // A queued toggle from an obsolete element must not overwrite current state.
    toggle(fixed, true);
    const returnVisit = browser(page.storage); await tick();
    assert.equal(group(returnVisit, 'crypto').open, true);
    assert.equal(group(returnVisit, 'fixed_income').open, false);
    assert.equal(page.calls(), 1);
    assert.equal(returnVisit.calls(), 0);
});

test('notifications preserve accordion state; errors retain data and expired auth clears groups', async () => {
    const page = browser(); await tick();
    page.window.investmentAllocationChart.select(0);
    toggle(group(page, 'fixed_income'), false);
    page.document.visibilityState = 'hidden'; page.change('b');
    page.window.emit('investments:changed', { detail: { revision: 'b' } });
    page.window.emit('investments:changed', { detail: { revision: 'b' } });
    await tick(); assert.equal(page.calls(), 1);
    page.document.visibilityState = 'visible'; page.document.emit('visibilitychange'); await tick();
    assert.equal(page.calls(), 2);
    assert.equal(page.window.investmentChart.config.type, 'bar');
    assert.equal(rows(page).length, 5);
    assert.equal(group(page, 'fixed_income').open, false);
    page.window.emit('investments:changed', { detail: { revision: 'b' } }); await tick();
    assert.equal(page.calls(), 2);
    page.change('c', 500); page.get('investment-refresh').emit('click'); await tick();
    assert.equal(rows(page).length, 5);
    assert.match(page.get('investment-load-status').textContent, /última atualização/);
    page.change('c', 403); page.get('investment-refresh').emit('click'); await tick();
    assert.equal(groups(page).length, 0);
    assert.equal(page.get('investment-total').textContent, '—');
});


test('refresh requests a CSRF protected position synchronization then reloads the dashboard', async () => {
    const page = browser(); await tick();
    page.get('investment-refresh').emit('click'); await tick();
    assert.equal(page.syncRequests.length, 1);
    assert.equal(page.syncRequests[0].url, '/investimentos/sincronizar-pluggy/');
    assert.equal(page.syncRequests[0].options.method, 'POST');
    assert.equal(page.syncRequests[0].options.headers['X-CSRFToken'], 'csrf-test');
    assert.equal(page.calls(), 2);
    assert.match(page.get('investment-load-status').textContent, /40 posições/);
});


test('progression identifies valuation adjustments without presenting them as contributions or realized income', async () => {
    const page = browser(new Map(), data => ({ ...data, progression_datasets: [
        { label: 'Renda fixa', color: 'rgba(139, 0, 0, 1)', names: ['06/08/2026', '11/11/2026'], values: [1000, 1800], valuation_adjustments: [0, 300] },
    ] }));
    await tick();
    const note = page.get('investment-chart-note');
    assert.equal(note.hidden, false);
    assert.match(asMoney(note.textContent), /11\/11\/2026.*R\$ 300,00/);
    assert.match(note.textContent, /não é um novo aporte nem lucro realizado/);
    page.get('investment-chart-toggle').emit('click');
    assert.equal(note.hidden, true);
});

test('progression keeps the valuation note hidden when history contains only cashflows', async () => {
    const page = browser(); await tick();
    assert.equal(page.get('investment-chart-note').hidden, true);
});


test('patrimony chart keeps cash during an internal transfer', async () => {
    const page = browser(new Map(), data => ({ ...data, progression_datasets: [
        { label: 'Moeda', color: 'rgba(151, 163, 177, 1)', names: ['01/01/2026', '02/01/2026'], values: [1000, 0] },
        { label: 'Renda fixa', color: 'rgba(71, 137, 187, 1)', names: ['01/01/2026', '02/01/2026'], values: [0, 1000] },
    ] }));
    await tick();
    const datasets = page.window.investmentChart.config.data.datasets;
    assert.equal(datasets.length, 2);
    assert.deepEqual([0, 1].map(index => datasets.reduce((sum, ds) => sum + ds.values[index], 0)), [1000, 1000]);
});

test('unmapped source positions are visible without increasing the displayed patrimony', async () => {
    const page = browser(new Map(), data => ({ ...data, source_coverage: { unmapped_positions: [
        { currency: 'BRL', value: '5638.21' }, { currency: 'USD', value: '100' },
    ] } }));
    await tick();
    const note = page.get('investment-source-note');
    assert.equal(note.hidden, false);
    assert.match(asMoney(note.textContent), /2 posição.*R\$ 5.638,21/);
    assert.match(note.textContent, /não estão incluídos no total nem no gráfico/);
    assert.equal(asMoney(page.get('investment-total').textContent), 'R$ 2.000,00');
});


test('patrimony and allocation share one ordered red palette, including cached source colors', async () => {
    const categories = paletteModule.investmentChartCategories;
    const page = browser(new Map(), data => ({ ...data, progression_datasets: [...categories].reverse().map(type => ({
        label: type.label, color: 'rgba(0, 0, 255, 1)', names: ['01/01/2026'], values: [100],
    })) }));
    await tick();
    const progression = page.window.investmentChart.config.data.datasets;
    assert.deepEqual(Array.from(progression, ds => ds.label), categories.map(type => type.label));
    assert.deepEqual(Array.from(progression, ds => ds.color), categories.map(type => type.color));
    const allocation = page.window.investmentAllocationChart.config.data;
    allocation.names.forEach((label, index) => {
        assert.equal(allocation.colors[index], progression.find(ds => ds.label === label).color);
    });
    const brightness = categories.map(type => type.color.match(/\d+/g).slice(0, 3).map(Number).reduce((sum, channel) => sum + channel, 0));
    assert.deepEqual(brightness, [...brightness].sort((a, b) => a - b));
});
