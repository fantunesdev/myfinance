import { enhanceSearchableSelect } from '../js/layout/elements/searchable-select.js';

const byId = id => document.getElementById(id);
const list = byId('investment-events');
const state = byId('event-state');
const token = document.querySelector('[name=csrfmiddlewaretoken]').value;
const money = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const labels = { new: 'Novo', historical: 'Histórico a conferir', conflict: 'Fonte alterada', linked: 'Vinculado', applied: 'Conciliado', ignored: 'Ignorado' };
const kinds = { buy: 'Compra', sell: 'Venda ou resgate', income: 'Provento', tax: 'Tributo', transfer: 'Transferência', amortization: 'Amortização', ambiguous: 'Natureza a conferir' };
const sourceKinds = { BUY: 'Compra', SELL: 'Venda ou resgate', INTEREST: 'Provento', TAX: 'Tributo', TRANSFER: 'Transferência', AMORTIZATION: 'Amortização' };
const movementKinds = { aporte: 'Aporte/aplicação', resgate: 'Resgate', rendimento: 'Rendimento', custo: 'Taxa/imposto', atualizacao: 'Avaliação' };
const pendingStates = new Set(['new', 'historical', 'conflict']);
const selected = new Map();
const contexts = new Map();
let page = 1;
let requestNumber = 0;
let poll;
let signature = '';
let stale = false;

function el(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
}
function date(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''));
    return match ? `${match[3]}/${match[2]}/${match[1]}` : 'Data a conferir';
}
function amount(value, absolute = false) {
    if (value === null || value === undefined || value === '' || !Number.isFinite(Number(value))) return 'Valor a conferir';
    return money.format(absolute ? Math.abs(Number(value)) : Number(value));
}
function feedback(message, error = false) {
    const target = byId('event-action-status');
    target.textContent = message;
    target.dataset.error = String(error);
    target.hidden = !message;
}
async function jsonResponse(response) {
    const loginRedirect = response.redirected && /\/login\/?$/.test(new URL(response.url, window.location.origin).pathname);
    if (loginRedirect || response.status === 401) {
        const error = Error('Entre novamente para continuar.');
        error.auth = true;
        throw error;
    }
    if (response.status >= 500) {
        throw Error(`Não foi possível carregar os dados. O servidor apresentou um erro (HTTP ${response.status}). Tente novamente.`);
    }
    if (!(response.headers.get('content-type') || '').includes('application/json')) {
        throw Error(response.status === 403
            ? 'Não foi possível validar a solicitação. Atualize a página e tente novamente.'
            : 'O servidor retornou uma resposta inesperada. Atualize a página e tente novamente.');
    }
    let data;
    try { data = await response.json(); }
    catch { throw Error('O servidor retornou uma resposta inválida. Atualize a página e tente novamente.'); }
    if (!response.ok) {
        const error = Error(data.detail || 'Não foi possível concluir a operação.');
        throw error;
    }
    return data;
}
async function post(url, data) {
    return jsonResponse(await fetch(url, { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: JSON.stringify(data) }));
}
const reconciliationHelp = {
    overview: `Esta tela confere o caminho do dinheiro: como ele entrou no caixa e em qual ativo foi aplicado. O caixa é o controle interno dessas entradas e saídas, não uma nova conta bancária.\n\nA revisar reúne pendências; Histórico reúne eventos registrados, vinculados ou ignorados; Extrato bancário mostra comprovantes para conferir débitos e créditos. Os contadores representam registros, não dinheiro.\n\nUm ativo pode já estar incluído no patrimônio por uma avaliação de saldo e ainda ter sua compra pendente no histórico. Conciliar documenta essa operação.`,
    collect: `Busca na Pluggy os eventos e comprovantes disponíveis e agenda seu processamento. A cobertura depende do que a instituição fornece: uma operação pode aparecer no banco e ainda não ter chegado aqui.\n\nDados incompletos continuam para revisão. Esta consulta de movimentações não substitui as avaliações independentes conferidas no produto.`,
    process: `Usa os dados já recebidos, sem consultar novamente a Pluggy. Tenta vincular registros existentes e registrar operações com informações completas e correspondência inequívoca.\n\nPode criar lançamentos financeiros comprovados; não é apenas uma simulação. Origem de dinheiro ausente, informações conflitantes e mais de uma correspondência mantêm a operação pendente.`,
    group: `Use quando um único débito bancário paga várias compras. Exemplo: uma compra de R$ 600 e outra de R$ 400 pagas por um único débito de R$ 1.000. Cada compra continua no seu ativo; somente o comprovante é compartilhado.\n\nMarque o checkbox para abrir a lista de compras possíveis. Esta compra já fica selecionada; marque na lista as outras que compartilham o débito. As opções são compras pendentes da mesma data, na página exibida, com pelo menos um comprovante bancário em comum. Essa compatibilidade não comprova sozinha a liquidação: confira os documentos. São necessárias pelo menos duas compras.\n\nDuas origens financiando uma única compra não formam um grupo de compras: selecione as entradas de origem na lista múltipla abaixo. Se não houver outra compra elegível, o checkbox fica desabilitado e o motivo aparece ao lado.`,
    transfer: `Selecione as duas pontas comprovadas de uma transferência de custódia: saída e entrada do mesmo ativo. Isso documenta a mudança de custódia sem criar um novo aporte externo. Uma ponta sozinha não forma a operação completa.`,
    funding: `São as entradas no caixa que financiaram a compra. Exemplo: R$ 950 de resgate e R$ 50 de provento financiam uma compra de R$ 1.000.\n\nMarque todas as entradas na lista múltipla. Os valores são distribuídos automaticamente até cobrir o débito e podem ser ajustados. A soma deve ser exatamente igual ao débito. Assim fica documentado como o dinheiro entrou no caixa e em qual ativo foi aplicado.`,
    'Como deseja resolver?': `Registrar operação cria os lançamentos de uma compra, resgate ou provento ainda não registrados. Exige comprovantes e, para compras, a origem do dinheiro.\n\nVincular a um lançamento existente associa o evento da Pluggy a uma operação já registrada, sem repeti-la. Uma avaliação de saldo não equivale ao registro da compra.\n\nIgnorar com justificativa encerra a pendência sem criar lançamentos e preserva o motivo. Eventos anteriores à abertura conciliada e alterações da fonte têm opções próprias para preservar os registros anteriores.`,
    'Lançamentos do MyFinance': `Mostra movimentações já registradas para este investimento, do tipo esperado, até sete dias antes ou depois do evento. Alguns resgates históricos também podem corresponder ao investimento consolidado de origem.\n\nSe estiver vazio, não foi encontrado lançamento compatível nessa seleção: a operação pode não ter sido registrada, estar em outro título ou data, ou existir apenas como avaliação de saldo. Não é uma lista de todos os lançamentos do aplicativo.\n\nSem lançamentos compatíveis, a opção de vínculo fica desabilitada. Para um evento novo cuja operação não foi registrada, use Registrar operação. Para eventos históricos, confira os registros anteriores antes de decidir pelo vínculo ou descarte justificado.`,
    'Liquidação na conta bancária': `É o comprovante da saída ou entrada efetiva de dinheiro na conta. Em uma compra, selecione o débito que pagou a aplicação; em um resgate ou provento, selecione o crédito recebido. Não é a origem que financiou a compra.\n\nAs opções são comprovantes efetivados em reais, da conexão correspondente, até sete dias antes ou depois, com o sentido esperado e sem vínculo com outra conciliação. Na confirmação, os valores também precisam corresponder.\n\nSe estiver vazio, o comprovante pode não ter sido recebido, estar fora do período, pendente, em outra moeda ou já utilizado. Consulte a Pluggy e confira o extrato; não escolha outro comprovante apenas para preencher o formulário.`,
    'Entradas de origem': `São créditos registrados no caixa, anteriores ou do mesmo dia da compra, com valor ainda disponível. Podem vir de aporte, resgate ou provento. Marque todas as entradas que financiaram esta compra; o sistema distribui o débito entre elas.\n\nSe uma entrada esperada não aparece, pode estar sem registro no caixa, já ter sido utilizada ou ter data posterior à compra. Um título aparecer zerado não significa que o resgate foi registrado com sua entrada no caixa.\n\nConfira primeiro o registro do dinheiro de origem. Não crie um novo aporte externo para substituir um resgate ou provento ausente no histórico.`,
    'Valor utilizado (R$)': `Informe quanto desta entrada financiou a compra. Ao selecionar a origem, o campo é preenchido com todo o saldo disponível. O valor continua editável e obrigatório.\n\nSe utilizou tudo, mantenha o valor preenchido; se utilizou parte, ajuste para a parcela utilizada. O restante continua disponível para outras operações. Cada origem deve ser selecionada uma única vez, e a soma precisa fechar exatamente o débito.`,
    'Custo comprovado da parcela vendida ou transferida (R$)': `É o principal ou custo de aquisição da parcela resgatada, vendida ou transferida, comprovado pelo histórico. Não é o saldo atual nem necessariamente o valor recebido. Permite separar devolução de principal de resultado realizado. Se faltarem provas, mantenha para revisão.`,
    'Custo adicional comprovado da nota conjunta (R$)': `Informe apenas despesas adicionais comprovadas da liquidação conjunta que ainda não estejam incluídas nas compras. Se não houver, mantenha zero. Não some novamente uma taxa já contida nos valores recebidos.`,
    'Justificativa da conferência': `Descreva o que foi conferido: data, valor, comprovante e, quando necessário, resgate ou provento de origem. Ao vincular ou ignorar, explique a correspondência ou o motivo de não criar lançamentos. A justificativa fica preservada no histórico.`,
    'O que este evento representa?': `Escolha a natureza comprovada pelo extrato e pelos documentos. O rótulo da instituição pode ser ambíguo. Uma venda também exige quantidade e custo conhecidos; não escolha a natureza apenas para concluir a pendência.`,
    'Como deseja conferir?': `Vincular associa o comprovante a um lançamento já registrado. Confirmar que já está incluído no histórico documenta essa conferência sem criar dinheiro. Quando disponível, Registrar resgate e compra exige as duas pontas comprovadas.`,
};
let helpNumber = 0;
let openHelp;
function helpIcon(topic, text) {
    const wrapper = el('span', undefined, 'reconciliation-info');
    const button = el('button', '?', 'reconciliation-info-button'); button.type = 'button';
    button.setAttribute('aria-label', 'Ajuda');
    const tooltip = el('span', undefined, 'reconciliation-tooltip');
    tooltip.id = `reconciliation-tooltip-${++helpNumber}`;
    tooltip.setAttribute('role', 'tooltip'); tooltip.hidden = true;
    button.setAttribute('aria-describedby', tooltip.id);
    tooltip.append(el('strong', topic));
    for (const paragraph of text.split('\n\n')) tooltip.append(el('span', paragraph, 'reconciliation-tooltip-paragraph'));
    let timer;
    const close = () => { clearTimeout(timer); tooltip.hidden = true; if (openHelp?.wrapper === wrapper) openHelp = null; };
    const showHelp = () => {
        clearTimeout(timer);
        if (openHelp?.wrapper !== wrapper) openHelp?.close();
        const rect = button.getBoundingClientRect();
        const above = window.innerHeight - rect.bottom < Math.min(280, rect.top);
        const room = above ? rect.top - 20 : window.innerHeight - rect.bottom - 20;
        tooltip.style.width = `${Math.min(440, window.innerWidth - 32)}px`;
        tooltip.style.maxHeight = `${Math.max(100, Math.min(window.innerHeight * 0.65, room))}px`;
        tooltip.hidden = false;
        const box = tooltip.getBoundingClientRect();
        tooltip.style.left = `${Math.max(12, Math.min(rect.left, window.innerWidth - box.width - 12))}px`;
        tooltip.style.top = `${Math.max(12, Math.min(above ? rect.top - box.height - 8 : rect.bottom + 8, window.innerHeight - box.height - 12))}px`;
        openHelp = { wrapper, close, button, show: showHelp };
    };
    wrapper.append(button, tooltip);
    wrapper.addEventListener('mouseenter', showHelp);
    wrapper.addEventListener('mouseleave', () => { if (document.activeElement !== button) timer = setTimeout(close, 180); });
    button.addEventListener('focus', showHelp);
    button.addEventListener('click', showHelp);
    wrapper.addEventListener('focusout', event => { if (!wrapper.contains(event.relatedTarget)) close(); });
    return wrapper;
}

function field(id, label, control) {
    const wrapper = el('div', undefined, 'reconciliation-field');
    control.id = id;
    const caption = el('label', label);
    if (control.getAttribute('role') === 'group') {
        caption.id = `${id}-label`;
        control.setAttribute('aria-labelledby', caption.id);
    } else caption.htmlFor = id;
    const heading = el('div', undefined, 'reconciliation-label-row');
    heading.append(caption);
    if (reconciliationHelp[label]) heading.append(helpIcon(label, reconciliationHelp[label]));
    wrapper.append(heading, control);
    return wrapper;
}
function choices(options) {
    const select = el('select');
    for (const [value, label] of options) {
        const option = el('option', label);
        option.value = value;
        select.append(option);
    }
    return select;
}
function multipleChoices(options) {
    const group = el('div', undefined, 'reconciliation-choices');
    group.setAttribute('role', 'group');
    for (const [value, label] of options) {
        const row = el('label', undefined, 'reconciliation-choice');
        const input = el('input'); input.type = 'checkbox'; input.value = value;
        row.append(input, el('span', label)); group.append(row);
    }
    return group;
}
function checkedIds(group) {
    return [...group.querySelectorAll('input:checked')].map(input => Number(input.value));
}
function section() { return el('fieldset'); }
function show(section, visible) { section.hidden = !visible; section.disabled = !visible; }
function numeric() {
    const input = el('input');
    input.type = 'number'; input.min = '0.01'; input.step = '0.01';
    return input;
}
function readFundingAmount(value) {
    const raw = value.trim();
    if (!raw) return '';
    let normalized;
    if (/^(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{0,2})?$/.test(raw)) {
        normalized = raw.replaceAll('.', '').replace(',', '.');
    } else if (/^\d+\.\d{1,2}$/.test(raw)) normalized = raw;
    else return null;
    const [whole, cents = ''] = normalized.split('.');
    return `${whole.replace(/^0+(?=\d)/, '')}.${cents.padEnd(2, '0')}`;
}
function formatFundingAmount(value) {
    if (!value) return '';
    const [whole, cents] = value.split('.');
    return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, '.')},${cents}`;
}
function fundingCents(value) {
    const normalized = readFundingAmount(String(value ?? ''));
    return normalized ? BigInt(normalized.replace('.', '')) : null;
}
function validateFundingAmount(input) {
    const value = readFundingAmount(input.value);
    let error = '';
    if (value === null) error = 'Informe um valor no formato 1.234,56, com até duas casas decimais.';
    else if (value) {
        const cents = BigInt(value.replace('.', ''));
        if (cents <= 0n) error = 'Informe um valor maior que zero.';
        else if (input.dataset.maximum && cents > BigInt(readFundingAmount(input.dataset.maximum).replace('.', ''))) {
            error = 'O valor utilizado não pode superar o saldo disponível desta origem.';
        }
    }
    input.setCustomValidity(error);
    return value;
}
function fundingAmountInput() {
    const input = el('input');
    input.type = 'text'; input.inputMode = 'decimal'; input.placeholder = '0,00';
    input.addEventListener('input', () => validateFundingAmount(input));
    input.addEventListener('blur', () => {
        const value = validateFundingAmount(input);
        if (value) input.value = formatFundingAmount(value);
    });
    return input;
}
function reviewOpen() { return Boolean(list.querySelector('details[data-review][open]')); }
function clearSelection() {
    selected.clear();
    for (const input of list.querySelectorAll('.group-event')) input.checked = false;
    updateSelection();
}
function updateSelection() {
    byId('event-selection').hidden = selected.size === 0;
    const transfer = [...selected.values()][0]?.kind === 'transfer';
    byId('selected-count').textContent = transfer
        ? `${selected.size} ponta(s) selecionada(s). Selecione origem e destino da transferência.`
        : `${selected.size} compra(s) selecionada(s). Use uma das selecionadas para confirmar a liquidação conjunta.`;
    for (const context of contexts.values()) context.refresh();
}
function facts(event, body) {
    const details = el('details', undefined, 'reconciliation-facts');
    details.append(el('summary', 'Dados recebidos da instituição'));
    const entries = [
        ['Data', date(event.facts.tradeDate || event.facts.date)],
        ['Tipo na instituição', sourceKinds[event.facts.type] || 'A conferir'],
        ['Valor informado', amount(event.facts.amount)],
        ['Valor líquido', amount(event.facts.netAmount)],
    ];
    if (event.facts.type === 'TRANSFER' && event.facts.movementType) entries.push(['Sentido', event.facts.movementType === 'DEBIT' ? 'Saída' : 'Entrada']);
    if (event.facts.quantity !== null && event.facts.quantity !== undefined) entries.push(['Quantidade', String(event.facts.quantity)]);
    if (event.facts.description) entries.push(['Descrição', event.facts.description]);
    const definition = el('dl');
    for (const [label, value] of entries) definition.append(el('dt', label), el('dd', value));
    details.append(definition); body.append(details);
}
function resolvedDetails(event, body) {
    const descriptions = {
        applied: 'Evento conferido e registrado. Nenhuma ação adicional é necessária.',
        linked: 'Evento vinculado aos lançamentos existentes. Nenhuma ação adicional é necessária.',
        ignored: 'Evento ignorado com justificativa.',
    };
    body.append(el('p', descriptions[event.state] || 'Evento concluído.'));
    if (event.operation?.automatic) body.append(el('p', 'Vinculado automaticamente a registros existentes, sem alterar saldos.', 'reconciliation-help'));
    if (event.state === 'ignored' && event.reason) body.append(el('p', event.reason, 'reconciliation-help'));
    if (event.operation?.event_count > 1) body.append(el('p', `Esta conciliação reúne ${event.operation.event_count} eventos. Os lançamentos e comprovantes abaixo correspondem ao conjunto.`, 'reconciliation-help'));
    if (event.matched_movements?.length) {
        body.append(el('h5', 'Lançamentos vinculados'));
        const records = el('ul', undefined, 'reconciliation-records');
        for (const movement of event.matched_movements) {
            records.append(el('li', `${date(movement.date)} · ${movementKinds[movement.type] || movement.type} · ${amount(movement.type === 'atualizacao' ? movement.current_value : movement.amount)} · ${movement.investment}`));
        }
        body.append(records);
    }
    if (event.settlements?.length) {
        body.append(el('h5', 'Comprovado na conta bancária'));
        const records = el('ul', undefined, 'reconciliation-records');
        for (const settlement of event.settlements) {
            const f = settlement.facts;
            records.append(el('li', `${date(f.date)} · ${f.type === 'DEBIT' ? 'Débito' : 'Crédito'} de ${amount(f.amount, true)} · ${f.description || 'Movimentação bancária'}`));
        }
        body.append(records);
    }
    facts(event, body);
}
function bankRow(entry) {
    const row = el('details', undefined, 'reconciliation-event');
    row.dataset.bankId = entry.id;
    if (!entry.review) row.dataset.review = 'true';
    const body = el('div', undefined, 'reconciliation-event-body');
    const f = entry.facts;
    const summary = el('summary');
    const description = el('span', undefined, 'reconciliation-event-description');
    description.append(el('strong', f.description || 'Movimentação bancária'),
        el('span', f.type === 'DEBIT' ? 'Saída da conta' : 'Entrada na conta', 'reconciliation-event-kind'));
    summary.append(el('span', date(f.date), 'reconciliation-event-date'), description,
        el('strong', amount(f.amount, true), 'reconciliation-event-amount'),
        el('span', entry.review ? entry.review.action === 'apply' ? 'Registrado pela integração' : entry.review.automatic ? 'Vínculo automático' : 'Conferido' : entry.prior_to_baseline ? 'Anterior à abertura' : 'A conferir', 'reconciliation-badge'));
    if (entry.review?.action !== 'apply') body.append(el('p', entry.purchase_options?.length
        ? 'O app identificou o resgate que financiou esta compra. Complete os dados que a instituição não informou para registrar o fluxo inteiro.'
        : entry.funding_for_debit ? 'Este resgate será registrado junto à compra de criptomoedas. Você não precisa cadastrar ou conferir as duas pontas separadamente.'
        : entry.maturity_options?.length ? 'Confira o lote que venceu para registrar o resgate e disponibilizar o dinheiro no caixa. Se o valor já foi contabilizado no histórico, use a opção correspondente.'
        : 'Este comprovante é a evidência bancária da operação. Vinculá-lo a um lançamento existente não movimenta dinheiro.', 'reconciliation-help'));
    if (entry.previously_reviewed) body.append(el('p', 'A instituição alterou este comprovante. Confira a nova versão; a conferência anterior foi preservada.', 'reconciliation-help'));
    if (entry.trade?.state === 'conflict') body.append(el('p', 'A instituição alterou dados usados nesta operação. Os lançamentos foram preservados. Compare a alteração antes de manter os registros.', 'reconciliation-help'));
    if (entry.prior_to_baseline) body.append(el('p', 'Comprovante anterior à abertura conciliada da carteira. Fica disponível para consulta e não é uma nova pendência. Isso não afirma que exista um lançamento individual correspondente.', 'reconciliation-help'));
    if (!entry.review && !entry.trade && /criptomoedas/i.test(f.description || '')) {
        body.append(el('p', 'O extrato não identifica a moeda nem a quantidade comprada. Esses dados precisam ser confirmados antes de registrar a compra.', 'reconciliation-help'));
    }
    let built = false;
    row.addEventListener('toggle', () => {
        if (row.open && !built) {
            built = true;
            if (entry.review) {
                body.append(el('p', entry.review.action === 'apply' ? entry.trade ? 'Resgate e compra registrados pela integração.' : 'Vencimento registrado no caixa após sua confirmação.' : entry.review.action === 'link' ? 'Vinculado a lançamento existente.' : 'Conferido como já incluído no histórico.'),
                    el('p', entry.review.evidence));
                if (entry.trade) body.append(el('p', `${entry.trade.source} → ${entry.trade.investment} · ${entry.trade.quantity.replace('.', ',')} ${entry.trade.symbol} · custo de ${amount(entry.trade.amount)}. O valor da compra não é uma cotação atual.`));
                if (entry.candidates.length) {
                    const records = el('details', undefined, 'reconciliation-facts');
                    records.append(el('summary', 'Ver lançamentos registrados'));
                    for (const m of entry.candidates) records.append(el('p', `${date(m.date)} · ${movementKinds[m.type] || 'Lançamento'} · ${m.investment} · ${amount(m.type === 'atualizacao' ? m.current_value : m.amount)}`));
                    body.append(records);
                }
            } else if (entry.funding_for_debit) {
                const openPurchase = el('button', 'Abrir compra de criptomoedas', 'btn btn-primary');
                openPurchase.type = 'button';
                openPurchase.addEventListener('click', () => {
                    const purchase = list.querySelector(`[data-bank-id="${entry.funding_for_debit}"]`);
                    if (purchase) { purchase.open = true; purchase.scrollIntoView({ block: 'start' }); }
                });
                body.append(openPurchase);
            } else bankForm(entry, body, row);
        }
        if (!row.open && stale && !reviewOpen()) load(true);
    });
    row.append(summary, body);
    return row;
}
function bankForm(entry, body, details) {
    const form = el('form', undefined, 'reconciliation-form');
    const key = `bank-${entry.id}`;
    const actions = [['', 'Selecione como conferir']];
    if (entry.trade?.state === 'conflict') actions.push(['keep', 'Manter os registros após conferir a alteração']);
    else {
        if (entry.maturity_options?.length) actions.push(['maturity', 'Registrar vencimento no caixa']);
        if (entry.purchase_options?.length) actions.push(['purchase', 'Registrar resgate e compra']);
        if (entry.candidates.length) actions.push(['link', 'Vincular a um lançamento existente']);
        actions.push(['covered', 'Confirmar que já está incluído no histórico']);
    }
    const action = choices(actions); action.required = true;
    if (entry.purchase_options?.length && !entry.candidates.length) action.value = 'purchase';
    const existing = choices([['', 'Selecione o lançamento correspondente'], ...entry.candidates.map(m =>
        [String(m.id), `${date(m.date)} · ${m.investment} · ${m.broker} · ${amount(m.amount)}`])]);
    const existingSection = section();
    existing.required = true;
    existingSection.append(field(`${key}-movement`, 'Lançamento já registrado', existing));
    const evidence = el('textarea'); evidence.required = true;
    evidence.placeholder = 'Explique qual registro ou histórico já inclui esta movimentação.';
    const evidenceField = field(`${key}-evidence`, 'Justificativa da conferência', evidence);
    if (actions.length === 2) {
        action.value = actions[1][0];
        form.append(el('p', `Ação disponível: ${actions[1][1]}`, 'reconciliation-help'));
    } else form.append(field(`${key}-action`, 'Como deseja conferir?', action));
    form.append(existingSection, evidenceField);
    const tradeSection = section();
    const source = choices((entry.purchase_options || []).map(c => [String(c.source_id), `${c.description} · resgate de ${amount(c.amount)}`]));
    const symbol = el('input'); symbol.type = 'text'; symbol.required = true; symbol.placeholder = 'Ex.: BTC';
    const quantity = el('input'); quantity.type = 'number'; quantity.step = '0.00000001'; quantity.min = '0.00000001'; quantity.required = true;
    tradeSection.append(el('p', 'O app identificou o resgate que financiou a compra. Confirme somente a criptomoeda e a quantidade que o extrato não trouxe.', 'reconciliation-help'),
        field(`${key}-source`, 'Resgate de origem', source), field(`${key}-symbol`, 'Criptomoeda', symbol),
        field(`${key}-quantity`, 'Quantidade recebida', quantity));
    form.append(tradeSection);
    const maturitySection = section();
    const maturitySource = choices([['', 'Selecione a LCI ou o lote que venceu'], ...(entry.maturity_options || []).map(c =>
        [String(c.source_id), `${c.description} · principal ${amount(c.principal)}`])]);
    maturitySource.required = true;
    const maturityPreview = el('p', 'Selecione o lote para conferir os valores.', 'reconciliation-help');
    maturityPreview.setAttribute('role', 'status');
    const maturityConfirmation = el('input'); maturityConfirmation.type = 'checkbox'; maturityConfirmation.required = true;
    const maturityLabel = el('label', undefined, 'reconciliation-choice');
    maturityLabel.append(maturityConfirmation, el('span', 'Conferi o lote e confirmo que este crédito é o seu vencimento integral.'));
    maturitySection.append(field(`${key}-maturity-source`, 'Investimento que venceu', maturitySource), maturityPreview,
        el('p', 'Ao confirmar, o app registra o resgate do lote e a entrada no caixa. Depois, o valor fica disponível em Entrada de origem da compra. Isso não cria um aporte externo nem registra a nova compra.', 'reconciliation-help'), maturityLabel);
    form.insertBefore(maturitySection, evidenceField);
    if (!entry.candidates.length && !entry.purchase_options?.length && !entry.maturity_options?.length) body.append(el('p', 'Não encontramos lançamento do mesmo valor e sentido próximo desta data. Se esta operação ainda não foi registrada, mantenha o comprovante pendente. A opção de histórico não cadastra compras ou resgates.', 'reconciliation-help'));
    const submit = el('button', 'Confirmar conferência', 'btn btn-primary'); submit.type = 'submit';
    const cancel = el('button', 'Fechar revisão', 'reconciliation-link'); cancel.type = 'button';
    cancel.addEventListener('click', () => { details.open = false; });
    const buttons = el('div', undefined, 'reconciliation-form-actions'); buttons.append(submit, cancel); form.append(buttons);
    let submitting = false;
    const refresh = () => {
        const purchasing = action.value === 'purchase';
        const maturing = action.value === 'maturity';
        show(maturitySection, maturing);
        show(existingSection, action.value === 'link'); show(tradeSection, purchasing);
        evidence.required = !purchasing;
        evidence.placeholder = maturing ? 'Descreva como conferiu o lote e o vencimento no banco.' : 'Explique qual registro ou histórico já inclui esta movimentação.';
        evidenceField.hidden = purchasing;
        submit.disabled = submitting || !action.value || (maturing && (!maturitySource.value || !maturityConfirmation.checked));
        submit.textContent = purchasing ? 'Registrar resgate e compra' : maturing ? 'Registrar vencimento no caixa' : action.value === 'covered' ? 'Confirmar inclusão no histórico' : 'Confirmar conferência';
    };
    maturitySource.addEventListener('change', () => {
        maturityConfirmation.checked = false;
        const option = (entry.maturity_options || []).find(c => String(c.source_id) === maturitySource.value);
        maturityPreview.textContent = option
            ? `Data: ${date(option.date)}. Principal: ${amount(option.principal)}. Recebido no caixa: ${amount(option.amount)}. Resultado líquido do lote: ${amount(option.net_gain)}.`
            : 'Selecione o lote para conferir os valores.';
        refresh();
    });
    maturityConfirmation.addEventListener('change', refresh);
    action.addEventListener('change', refresh);
    form.addEventListener('submit', async event => {
        event.preventDefault(); if (submitting) return;
        submitting = true; refresh();
        try {
            if (action.value === 'maturity') {
                const option = entry.maturity_options.find(c => String(c.source_id) === maturitySource.value);
                if (!option || !maturityConfirmation.checked) throw Error('Selecione e confira o lote que venceu.');
                await post(`${list.dataset.reviewBase}extrato/${entry.id}/`, {
                    action: 'maturity', revision: entry.revision, source_id: option.source_id,
                    confirmation: option.confirmation, evidence: evidence.value,
                });
                feedback('Vencimento registrado. O crédito está disponível em Entrada de origem da compra.');
            } else if (action.value === 'purchase') {
                const option = entry.purchase_options.find(c => String(c.source_id) === source.value);
                await post(`${list.dataset.reviewBase}extrato/${entry.id}/comprar/`, {
                    revision: entry.revision, source_id: option.source_id, credit_id: option.credit_id,
                    symbol: symbol.value, quantity: quantity.value, evidence: evidence.value,
                });
                feedback('Resgate e compra registrados. Os dois comprovantes estão em Extrato → Conferidos.');
            } else {
                await post(`${list.dataset.reviewBase}extrato/${entry.id}/`, {
                revision: entry.revision, action: action.value,
                movement_id: action.value === 'link' ? Number(existing.value) : null, evidence: evidence.value,
                });
                feedback('Comprovante conferido sem alterar saldos. Consulte-o em Extrato → Conferidos.');
            }
            await load(true);
        } catch (error) { feedback(error.message, true); }
        finally { submitting = false; refresh(); }
    });
    body.append(form); refresh();
}
function compatiblePurchases(left, right) {
    return left.id !== right.id && right.state === 'new' && right.kind === 'buy' && right.mapped !== false
        && (left.facts.tradeDate || left.facts.date).slice(0, 10) === (right.facts.tradeDate || right.facts.date).slice(0, 10)
        && left.cash_candidates.some(cash => right.cash_candidates.some(other => other.id === cash.id));
}
function reviewForm(event, body, data, details) {
    if (event.state === 'historical') body.append(el('p', 'Este evento é anterior ao saldo conciliado. Vincule-o a um registro existente para evitar uma nova aplicação sobre o mesmo dinheiro.', 'reconciliation-help'));
    else if (event.state === 'conflict') {
        body.append(el('p', 'A instituição alterou um evento já conferido. Compare os dados e os lançamentos antes de manter os registros atuais.', 'reconciliation-help'));
        if (event.reason) body.append(el('p', event.reason, 'reconciliation-help'));
        if (event.matched_movements?.length) {
            const records = el('ul', undefined, 'reconciliation-records');
            for (const m of event.matched_movements) records.append(el('li', `${date(m.date)} · ${movementKinds[m.type] || m.type} · ${amount(m.type === 'atualizacao' ? m.current_value : m.amount)} · ${m.investment}`));
            body.append(records);
        }
    } else if (event.reason) body.append(el('p', event.reason, 'reconciliation-help'));
    facts(event, body);
    const form = el('form', undefined, 'reconciliation-form');
    const key = `event-${event.id}`;
    const actions = event.state === 'conflict' ? [['keep', 'Manter os registros atuais']]
        : event.state === 'historical' ? [['link', 'Vincular a um lançamento existente'], ['ignore', 'Ignorar com justificativa']]
        : [['link', 'Vincular a um lançamento existente'], ['apply', 'Registrar operação'], ['ignore', 'Ignorar com justificativa']];
    const action = choices(actions);
    action.required = true;
    const linkOption = action.querySelector('option[value="link"]');
    if (linkOption && !event.candidates.length) {
        linkOption.disabled = true;
        linkOption.textContent += ' — sem lançamentos compatíveis';
        if (event.state === 'historical') {
            const placeholder = el('option', 'Selecione como deseja resolver');
            placeholder.value = ''; placeholder.disabled = true; placeholder.selected = true;
            action.prepend(placeholder);
        }
    }
    if (event.state === 'new' && !event.candidates.length && event.mapped !== false) action.value = 'apply';
    form.append(field(`${key}-action`, 'Como deseja resolver?', action));
    const destinationSection = section();
    const destination = choices([
        ['', 'Selecione o investimento de destino'],
        ...(event.investment_options || []).map(item => [String(item.id), item.label]),
        ['new', 'Criar um novo investimento com dados da Pluggy'],
    ]);
    destination.id = `${key}-destination-select`;
    destination.required = true;
    const destinationPicker = el('div', undefined, 'searchable-select investment-destination-searchable');
    const destinationSearch = el('input');
    destinationSearch.id = `${destination.id}_search`;
    destinationSearch.className = 'form-control';
    destinationSearch.type = 'text';
    destinationSearch.setAttribute('role', 'combobox');
    destinationSearch.setAttribute('aria-autocomplete', 'list');
    destinationSearch.setAttribute('aria-expanded', 'false');
    destinationSearch.setAttribute('aria-haspopup', 'listbox');
    destinationSearch.setAttribute('aria-controls', `${destination.id}_results`);
    destinationSearch.autocomplete = 'off';
    destinationSearch.placeholder = 'Digite para buscar pelo nome do investimento';
    destinationSearch.hidden = true;
    const destinationResults = el('ul', undefined, 'searchable-select-results');
    destinationResults.id = `${destination.id}_results`;
    destinationResults.setAttribute('role', 'listbox');
    destinationResults.setAttribute('aria-label', 'Investimento de destino');
    destinationResults.dataset.emptyMessage = 'Nenhum investimento encontrado.';
    destinationResults.hidden = true;
    destinationSearch.addEventListener('input', () => {
        if (destination.value) {
            destination.value = '';
            destination.dispatchEvent(new Event('change', { bubbles: true }));
        }
    });
    destinationPicker.append(destination, destinationSearch, destinationResults);
    const destinationField = field(`${key}-destination`, 'Investimento de destino', destinationPicker);
    destinationField.querySelector('label').htmlFor = destinationSearch.id;
    destinationSection.append(destinationField);
    const createFields = section();
    const createAsset = choices([['', 'Selecione o ativo'], ...(event.asset_options || []).map(item => [String(item.id), item.label]), ['new', 'Criar novo ativo']]);
    const createBroker = choices([['', 'Selecione a instituição'], ...(event.broker_options || []).map(item => [String(item.id), item.label])]);
    if ((event.broker_options || []).length === 1) createBroker.value = String(event.broker_options[0].id);
    const createAssetName = el('input'); createAssetName.type = 'text'; createAssetName.maxLength = 120;
    createAssetName.value = event.asset_default || ''; createAssetName.placeholder = 'Nome do ativo, por exemplo LCI pré 180 dias';
    const createDescription = el('input'); createDescription.type = 'text'; createDescription.maxLength = 140;
    createDescription.placeholder = 'Nome opcional para esta aplicação';
    const createAssetNameField = field(`${key}-new-asset-name`, 'Nome do novo ativo', createAssetName);
    createAssetNameField.hidden = true;
    createFields.append(field(`${key}-new-asset`, 'Ativo', createAsset), createAssetNameField, field(`${key}-new-broker`, 'Instituição', createBroker),
        field(`${key}-new-description`, 'Descrição da aplicação (opcional)', createDescription),
        el('p', 'Data inicial e vencimento serão preenchidos com os dados recebidos quando disponíveis. A posição externa e seu identificador serão preservados.', 'reconciliation-help'));
    createFields.hidden = true;
    destinationSection.append(createFields);
    if (!(event.investment_options || []).length && !(event.asset_options || []).length) {
        destinationSection.append(el('p', 'Cadastre primeiro um ativo do tipo correspondente em Investimentos, ou escolha outro evento para revisar.', 'reconciliation-help'));
    }
    form.append(destinationSection);
    if (linkOption?.disabled) form.append(el('p', 'Vínculo indisponível: não há lançamentos do tipo esperado para este investimento até sete dias antes ou depois do evento. Uma avaliação de saldo não é o registro da operação.', 'reconciliation-help'));
    const existingSection = section();
    const existing = multipleChoices(event.candidates.map(m => [String(m.id), `${date(m.date)} · ${movementKinds[m.type] || m.type} · ${amount(m.amount)}${m.legacy ? ` · ${m.investment__description} (registro consolidado)` : ''}${m.description ? ` · ${m.description.slice(0, 80)}` : ''}`]));
    existingSection.append(field(`${key}-existing`, 'Lançamentos do MyFinance', existing));
    if (!event.candidates.length) existingSection.append(el('p', 'Não foi encontrado lançamento do tipo esperado para este investimento até sete dias antes ou depois do evento. Uma avaliação de saldo não equivale ao registro da operação. Consulte a ajuda para conferir os próximos passos.', 'reconciliation-help'));
    if (event.candidates.some(m => m.legacy)) existingSection.append(el('p', 'Há um resgate compatível no investimento consolidado que financiou a abertura deste título. Confira a correspondência antes de vinculá-lo; o vínculo não move dinheiro.', 'reconciliation-help'));
    form.append(existingSection);
    const classificationSection = section();
    const classificationOptions = [['', 'Selecione a natureza comprovada'], ['income', 'Provento recebido']];
    if (Number(event.facts.quantity) > 0) classificationOptions.push(['sell', 'Venda com quantidade comprovada']);
    const classification = choices(classificationOptions);
    classification.required = true;
    classificationSection.append(field(`${key}-kind`, 'O que este evento representa?', classification)); form.append(classificationSection);
    const cashSection = section();
    const cash = multipleChoices(event.cash_candidates.map(c => [String(c.id), `${date(c.facts.date)} · ${c.facts.type === 'DEBIT' ? 'Débito' : 'Crédito'} ${amount(c.facts.amount, true)} · ${c.facts.description || 'Movimentação bancária'}`]));
    cashSection.append(field(`${key}-cash`, 'Liquidação na conta bancária', cash));
    const linkIncomeCashHelp = el('p', 'Ao vincular este rendimento existente a um crédito bancário, o MyFinance também registra a entrada líquida no caixa. O rendimento não é duplicado.', 'reconciliation-help');
    linkIncomeCashHelp.hidden = true;
    cashSection.append(linkIncomeCashHelp);
    if (!event.cash_candidates.length) cashSection.append(el('p', 'Não há comprovante bancário elegível. Ele pode não ter sido recebido, estar fora do período, pendente, em outra moeda ou já utilizado. Consulte a Pluggy e confira o extrato.', 'reconciliation-help'));
    form.append(cashSection);
    const principalSection = section();
    const principal = numeric(); principal.required = true;
    principalSection.append(field(`${key}-principal`, 'Custo comprovado da parcela vendida ou transferida (R$)', principal)); form.append(principalSection);
    const fundingSection = section();
    const fundingHeading = el('h5', 'De onde saiu o dinheiro?');
    fundingHeading.append(helpIcon('De onde saiu o dinheiro?', reconciliationHelp.funding));
    fundingSection.append(fundingHeading, el('p', 'Marque as entradas de caixa utilizadas para financiar este débito.', 'reconciliation-help'));
    const allocationRows = el('div');
    const fundingSummary = el('p', undefined, 'reconciliation-funding-summary');
    fundingSummary.setAttribute('aria-live', 'polite');
    const purchaseCents = fundingCents(event.facts.netAmount ?? event.facts.amount);
    function updateFundingSummary() {
        const allocated = [...allocationRows.children].reduce((sum, row) => {
            const credit = row.querySelector('[data-credit]');
            const value = row.querySelector('[data-amount]');
            const cents = credit.value ? fundingCents(value.value) : null;
            return sum + (cents || 0n);
        }, 0n);
        const difference = purchaseCents === null ? null : purchaseCents - allocated;
        fundingSummary.dataset.state = difference === null ? 'unknown'
            : difference === 0n ? 'balanced' : difference > 0n ? 'incomplete' : 'exceeded';
        if (difference === null) {
            fundingSummary.textContent = `Total das origens: ${money.format(Number(allocated) / 100)}. Valor do débito indisponível para comparação.`;
        } else if (difference === 0n) {
            fundingSummary.textContent = `Total das origens: ${money.format(Number(allocated) / 100)} · Débito: ${money.format(Number(purchaseCents) / 100)}. Valores fecham.`;
        } else if (difference > 0n) {
            fundingSummary.textContent = `Total das origens: ${money.format(Number(allocated) / 100)} · Débito: ${money.format(Number(purchaseCents) / 100)} · Faltam ${money.format(Number(difference) / 100)}.`;
        } else {
            fundingSummary.textContent = `Total das origens: ${money.format(Number(allocated) / 100)} · Débito: ${money.format(Number(purchaseCents) / 100)} · Excede em ${money.format(Number(-difference) / 100)}.`;
        }
    }
    const available = data.credits.filter(c => c.date <= (event.facts.tradeDate || event.facts.date).slice(0, 10));
    const availableById = new Map(available.map(item => [String(item.id), item]));
    const fundingSources = multipleChoices(available.map(c => [String(c.id), `${date(c.date)} · ${amount(c.available)} disponíveis${c.notes ? ` · ${c.notes.slice(0, 65)}` : ''}`]));
    fundingSection.append(field(`${key}-credits`, 'Entradas de origem', fundingSources));
    const allocationInputs = new Map();
    function syncAllocations() {
        const previous = new Map([...allocationInputs].map(([id, input]) => [id, input.value]));
        const chosen = checkedIds(fundingSources).map(String);
        allocationRows.replaceChildren();
        allocationInputs.clear();
        let remaining = purchaseCents;
        chosen.forEach((id, index) => {
            const credit = availableById.get(id);
            if (!credit) return;
            const row = el('div', undefined, 'reconciliation-allocation');
            const source = el('span', `${date(credit.date)} · ${amount(credit.available)} disponíveis${credit.notes ? ` · ${credit.notes.slice(0, 65)}` : ''}`, 'reconciliation-allocation-source');
            const creditId = el('input'); creditId.type = 'hidden'; creditId.value = id; creditId.dataset.credit = 'true';
            const value = fundingAmountInput(); value.required = true; value.dataset.amount = 'true';
            value.dataset.maximum = credit.available;
            if (previous.has(id)) value.value = previous.get(id);
            else {
                const availableCents = fundingCents(credit.available);
                const usedCents = remaining === null ? availableCents : (availableCents < remaining ? availableCents : remaining);
                value.value = usedCents > 0n ? formatFundingAmount(`${usedCents / 100n}.${String(usedCents % 100n).padStart(2, '0')}`) : '';
            }
            const currentCents = fundingCents(value.value);
            if (remaining !== null && currentCents !== null) remaining -= currentCents;
            allocationInputs.set(id, value);
            value.addEventListener('input', updateFundingSummary);
            row.append(source, creditId, field(`${key}-amount-${index}`, 'Valor utilizado (R$)', value));
            allocationRows.append(row);
        });
        updateFundingSummary();
    }
    fundingSources.addEventListener('change', () => { syncAllocations(); refresh(); });
    if (!available.length) fundingSection.append(el('p', 'Não há entradas de caixa com saldo disponível até a data da compra. A entrada pode estar sem registro, já utilizada ou ter data posterior. Confira o aporte, resgate ou provento que forneceu o dinheiro antes de registrar a compra.', 'reconciliation-help'));
    fundingSection.append(allocationRows, fundingSummary); form.append(fundingSection);
    const feeSection = section();
    const sharedCost = numeric(); sharedCost.min = '0'; sharedCost.value = '0';
    feeSection.append(field(`${key}-fee`, 'Custo adicional comprovado da nota conjunta (R$)', sharedCost)); form.append(feeSection);
    const evidence = el('textarea'); evidence.required = true;
    evidence.placeholder = 'Descreva a correspondência com o extrato ou o motivo da decisão.';
    form.append(field(`${key}-evidence`, 'Justificativa da conferência', evidence));
    const groupHint = el('p', undefined, 'reconciliation-help'); form.append(groupHint);
    const buttons = el('div', undefined, 'reconciliation-form-actions');
    const submit = el('button', 'Confirmar', 'btn btn-primary'); submit.type = 'submit';
    const cancel = el('button', 'Fechar revisão', 'reconciliation-link'); cancel.type = 'button';
    cancel.addEventListener('click', () => { details.open = false; });
    const submitHelp = el('small', undefined, 'reconciliation-submit-help');
    buttons.append(submit, cancel); form.append(buttons, submitHelp);
    let submitting = false;
    let groupInput;
    let purchaseSection;
    let purchaseTotal;
    const purchaseInputs = new Map();
    const otherPurchases = event.kind === 'buy' ? (data.events || []).filter(other => compatiblePurchases(event, other)) : [];
    const refresh = () => {
        const applying = action.value === 'apply';
        const kind = classification.value || event.kind;
        const grouped = selected.has(event.id) && selected.size > 1;
        const transfer = kind === 'transfer';
        show(existingSection, action.value === 'link');
        show(destinationSection, applying && event.mapped === false);
        show(classificationSection, applying && (event.source_kind || event.kind) === 'ambiguous');
        show(cashSection, (applying && !transfer) || (action.value === 'link' && event.cash_candidates.length > 0));
        const linkingIncomeCash = action.value === 'link' && event.kind === 'income'
            && checkedIds(existing).length > 0 && checkedIds(cash).length > 0;
        show(linkIncomeCashHelp, linkingIncomeCash);
        show(principalSection, applying && ['sell', 'transfer'].includes(kind));
        show(fundingSection, applying && ['buy', 'tax'].includes(kind));
        show(feeSection, applying && kind === 'buy' && grouped);
        groupHint.hidden = !applying || !transfer;
        groupHint.textContent = 'Selecione as duas pontas da transferência para registrar a operação conjunta.';
        if (groupInput) groupInput.checked = selected.has(event.id);
        if (purchaseSection) {
            show(purchaseSection, applying && selected.has(event.id));
            for (const [id, input] of purchaseInputs) input.checked = selected.has(id);
            purchaseTotal.textContent = `Compras selecionadas: ${amount([...selected.values()].reduce((sum, item) => sum + Number(item.facts.netAmount ?? item.facts.amount), 0))}. Confira a soma com o débito e os custos comprovados.`;
        }
        const needsGroup = applying && (transfer || (event.kind === 'buy' && groupInput?.checked)) && !grouped;
        const creating = destination.value === 'new';
        createFields.hidden = !creating;
        createAssetNameField.hidden = createAsset.value !== 'new';
        const needsDestination = applying && event.mapped === false
            && (!destination.value || (creating ? (!createAsset.value || (createAsset.value === 'new' && !createAssetName.value.trim()) || !createBroker.value) : !(event.investment_options || []).length));
        const blockedBy = [];
        if (submitting) blockedBy.push('submitting');
        if (!action.value) blockedBy.push('action');
        if (needsGroup) blockedBy.push('group');
        if (event.mapped === false && action.value === 'link') blockedBy.push('investment-link');
        if (needsDestination) blockedBy.push((event.investment_options || []).length || creating ? 'investment-destination' : 'no-investment-options');
        const disabled = blockedBy.length > 0;
        submit.dataset.blockedBy = blockedBy.join(',');
        submit.dataset.destination = destination.value;
        submit.dataset.mapped = String(event.mapped);
        submit.dataset.fundingSources = String(checkedIds(fundingSources).length);
        submit.disabled = disabled;
        submitHelp.hidden = !disabled || submitting;
        submitHelp.textContent = !action.value ? 'Escolha como deseja resolver o evento.'
            : needsDestination && creating && createAsset.value === 'new' && !createAssetName.value.trim() ? 'Informe um nome para o novo ativo.'
                : needsDestination && !creating && !(event.investment_options || []).length ? 'Não há investimento ativo sem vínculo com a Pluggy disponível. Use “Criar um novo investimento” ou cadastre outro investimento.'
                : needsDestination ? 'Selecione o investimento de destino no início deste formulário para liberar o registro.'
                    : needsGroup ? (transfer ? 'Selecione as duas pontas da transferência.' : 'Marque outra compra na lista do grupo ou desmarque “Agrupar com outras compras”.')
                        : event.mapped === false && action.value === 'link' ? 'Associe o evento a um investimento antes de vincular um lançamento.' : '';
        submit.textContent = action.value === 'link' && linkingIncomeCash
            ? 'Vincular rendimento e registrar crédito no caixa'
            : { link: 'Vincular lançamento', apply: grouped ? `Confirmar ${selected.size} eventos selecionados` : 'Registrar operação', ignore: 'Ignorar evento', keep: 'Manter registros atuais' }[action.value] || 'Selecione como deseja resolver';
    };
    contexts.set(event.id, { refresh, action });
    action.addEventListener('change', () => {
        if (action.value !== 'apply' && selected.has(event.id)) clearSelection();
        refresh();
    }); classification.addEventListener('change', refresh); destination.addEventListener('change', refresh);
    createAsset.addEventListener('change', refresh); createBroker.addEventListener('change', refresh);
    createAssetName.addEventListener('input', refresh);
    cash.addEventListener('change', refresh); existing.addEventListener('change', refresh);
    if (event.state === 'new' && ['buy', 'transfer'].includes(event.kind) && event.mapped !== false) {
        const group = el('label', undefined, 'reconciliation-group');
        const input = el('input'); input.type = 'checkbox'; input.className = 'group-event'; input.dataset.id = event.id;
        groupInput = input;
        if (event.kind === 'buy') input.disabled = !otherPurchases.length;
        group.append(input, el('span', event.kind === 'buy' ? 'Agrupar com outras compras da mesma liquidação' : 'Selecionar esta ponta de uma transferência'));
        input.addEventListener('change', () => {
            if (input.checked) {
                if (selected.size && ([...selected.values()][0].kind !== event.kind || (event.kind === 'buy' && [...selected.values()].some(other => other.id !== event.id && !compatiblePurchases(event, other))))) {
                    input.checked = false; feedback('Agrupe apenas compras da mesma data e com liquidação em comum, ou as pontas da mesma transferência.', true); return;
                }
                selected.set(event.id, event); action.value = 'apply';
            } else if (event.kind === 'buy') selected.clear();
            else selected.delete(event.id);
            updateSelection();
        });
        const grouping = el('div', undefined, 'reconciliation-group-row');
        grouping.append(group, helpIcon(event.kind === 'buy' ? 'Agrupar compras' : 'Transferência', reconciliationHelp[event.kind === 'buy' ? 'group' : 'transfer']));
        body.append(grouping);
        if (event.kind === 'buy') {
            purchaseSection = section();
            purchaseSection.className = 'reconciliation-purchase-list';
            purchaseSection.append(el('legend', 'Compras para a mesma liquidação'), el('p', 'Esta compra já está selecionada. Marque as outras compras que foram pagas pelo mesmo débito. A lista mostra possibilidades; confira o comprovante antes de confirmar.', 'reconciliation-help'));
            const options = el('div', undefined, 'reconciliation-choices');
            for (const other of otherPurchases) {
                const label = el('label', undefined, 'reconciliation-choice');
                const checkbox = el('input'); checkbox.type = 'checkbox'; checkbox.dataset.groupPurchase = other.id;
                label.append(checkbox, el('span', `${date(other.facts.tradeDate || other.facts.date)} · ${other.titles.join(', ')} · ${amount(other.facts.netAmount ?? other.facts.amount)}`));
                checkbox.addEventListener('change', () => {
                    if (checkbox.checked) {
                        selected.set(event.id, event); selected.set(other.id, other); action.value = 'apply';
                    } else selected.delete(other.id);
                    updateSelection();
                });
                purchaseInputs.set(other.id, checkbox); options.append(label);
            }
            purchaseTotal = el('p', undefined, 'reconciliation-help'); purchaseTotal.setAttribute('role', 'status');
            purchaseSection.append(options, purchaseTotal); body.append(purchaseSection);
        }
        if (event.kind === 'buy' ? !otherPurchases.length : !(data.events || []).some(other => other.id !== event.id && other.state === 'new' && other.kind === event.kind && other.mapped !== false)) {
            body.append(el('p', event.kind === 'buy' ? 'Agrupamento indisponível: não há outra compra da mesma data com comprovante bancário em comum na lista exibida. São necessárias pelo menos duas compras da mesma liquidação.' : 'A outra ponta da transferência não está disponível na lista exibida. As duas pontas são necessárias para confirmar o conjunto.', 'reconciliation-help'));
        }
    }
    if (event.mapped === false) body.append(el('p', 'O investimento ainda precisa ser associado ao cadastro correto antes de vincular ou registrar a operação.', 'reconciliation-help'));
    form.addEventListener('submit', async e => {
        e.preventDefault();
        if (submitting) return;
        submitting = true; submit.disabled = true;
        try {
            if (action.value === 'link' && !checkedIds(existing).length) throw Error('Marque ao menos um lançamento do MyFinance para vincular.');
            if (action.value === 'apply' && event.kind !== 'transfer' && !checkedIds(cash).length) throw Error('Marque a liquidação na conta bancária antes de registrar a operação.');
            if (action.value === 'apply' && ['buy', 'tax'].includes(event.kind) && !checkedIds(fundingSources).length) throw Error('Marque as entradas de origem que financiaram o débito.');
            const grouped = action.value === 'apply' && selected.has(event.id) && selected.size > 1;
            const allocations = !fundingSection.hidden ? [...allocationRows.children].map(row => ({ credit_id: Number(row.querySelector('[data-credit]').value), amount: readFundingAmount(row.querySelector('[data-amount]').value) })) : [];
            if (new Set(allocations.map(a => a.credit_id)).size !== allocations.length) throw Error('Selecione cada entrada de origem uma única vez.');
            await post(`${list.dataset.reviewBase}${event.id}/`, {
                revision: event.revision, action: action.value, evidence: evidence.value,
                events: grouped ? [...selected.values()].map(item => ({ id: item.id, revision: item.revision })) : [],
                movement_ids: !existingSection.hidden ? checkedIds(existing) : [],
                cash_ids: !cashSection.hidden ? checkedIds(cash) : [],
                investment_id: action.value === 'apply' && event.mapped === false && destination.value !== 'new' ? destination.value : null,
                create_investment: action.value === 'apply' && destination.value === 'new'
                    ? { asset_id: createAsset.value, asset_description: createAssetName.value,
                        broker_id: createBroker.value, description: createDescription.value } : null,
                allocations, principal: !principalSection.hidden ? principal.value : null,
                kind: !classificationSection.hidden ? classification.value : null,
                shared_cost: !feeSection.hidden ? sharedCost.value || '0' : '0',
            });
            feedback('Conciliação registrada.'); clearSelection();
            await load(true);
        } catch (error) { feedback(error.message, true); }
        finally { submitting = false; refresh(); }
    });
    body.append(form);
    enhanceSearchableSelect(destination);
    refresh();
}
function eventRow(event, data) {
    const details = el('details', undefined, 'reconciliation-event');
    if (pendingStates.has(event.state)) details.dataset.review = 'true';
    const summary = el('summary');
    const description = el('span', undefined, 'reconciliation-event-description');
    description.append(el('strong', event.titles.join(', ') || 'Investimento a identificar', 'reconciliation-event-title'), el('span', kinds[event.kind] || 'Natureza a conferir', 'reconciliation-event-kind'));
    const badge = el('span', labels[event.state] || 'A conferir', 'reconciliation-badge'); badge.dataset.state = event.state;
    summary.append(el('span', date(event.facts.tradeDate || event.facts.date), 'reconciliation-event-date'), description,
        el('strong', amount(event.facts.netAmount ?? event.facts.amount), 'reconciliation-event-amount'), badge);
    const body = el('div', undefined, 'reconciliation-event-body');
    let built = false;
    details.addEventListener('toggle', () => {
        if (details.open && !built) {
            built = true;
            if (pendingStates.has(event.state)) reviewForm(event, body, data, details);
            else resolvedDetails(event, body);
        }
        if (!details.open && stale && !reviewOpen()) load(true);
    });
    details.append(summary, body); return details;
}
function collectionStatus(jobs) {
    const running = jobs.find(j => ['queued', 'running'].includes(j.state));
    byId('history-collect').disabled = Boolean(running);
    let text = '';
    if (running) {
        text = running.state === 'queued' ? 'Consulta aguardando início…' : running.progress.total_titles
            ? `Consultando ${running.progress.titles || 0} de ${running.progress.total_titles} investimentos…` : 'Consultando movimentações…';
    } else if (jobs[0]?.state === 'failed') text = 'A última consulta não foi concluída. Tente novamente.';
    else if (jobs[0]?.finished_at) {
        const finished = new Date(jobs[0].finished_at);
        text = Number.isNaN(finished.getTime()) ? 'Última consulta concluída.' : `Última consulta: ${finished.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}.`;
    }
    byId('history-status').textContent = text;
    return Boolean(running);
}
async function load(force = false) {
    const request = ++requestNumber;
    clearTimeout(poll); list.setAttribute('aria-busy', 'true');
    try {
        const response = await fetch(`${list.dataset.url}?page=${page}&state=${encodeURIComponent(state.value)}`, { credentials: 'same-origin' });
        const data = await jsonResponse(response);
        if (request !== requestNumber) return;
        page = data.page;
        byId('pending-count').textContent = data.summary.pending;
        byId('resolved-count').textContent = data.summary.resolved;
        byId('bank-count').textContent = data.summary.bank_pending ?? 0;
        const bank = ['bank', 'bank_history', 'bank_prior'].includes(state.value);
        const bankHistory = state.value === 'bank_history';
        const bankPrior = state.value === 'bank_prior';
        byId('bank-filter').hidden = !bank;
        if (bank) byId('bank-view').value = state.value;
        const running = collectionStatus(data.jobs);
        const nextSignature = JSON.stringify([state.value, page, data.events, data.credits, data.bank_entries]);
        if (force || !reviewOpen() || signature === nextSignature) {
            if (force || signature !== nextSignature) {
                selected.clear(); contexts.clear(); updateSelection();
                list.replaceChildren(...(bank ? (data.bank_entries || []).map(bankRow) : data.events.map(event => eventRow(event, data))));
                signature = nextSignature;
            }
            stale = false;
        } else stale = true;
        byId('event-updates').hidden = !stale;
        const empty = data.count === 0;
        byId('event-empty').hidden = !empty || stale;
        const pending = state.value === 'pending';
        byId('empty-title').textContent = pending && data.summary.total ? 'Nenhum evento precisa de revisão' : pending ? 'Nenhuma movimentação consultada' : 'Histórico vazio';
        byId('empty-description').textContent = pending && data.summary.resolved
            ? `${data.summary.resolved} eventos concluídos estão disponíveis no histórico.`
            : pending ? 'Consulte a Pluggy para buscar movimentações dos seus investimentos.' : 'Os eventos aparecerão aqui depois de serem conciliados ou ignorados.';
        byId('show-history').hidden = !pending || !data.summary.resolved;
        byId('empty-icon').textContent = pending && data.summary.total ? '✓' : '—';
        if (bank) {
            byId('empty-title').textContent = bankPrior ? 'Nenhum comprovante anterior à abertura' : bankHistory ? 'Nenhum comprovante conferido' : 'Nenhuma movimentação de investimento sem vínculo';
            byId('empty-description').textContent = 'Use o filtro do extrato para alternar entre comprovantes a conferir e conferidos.';
        }
        byId('event-help').hidden = empty || stale;
        byId('event-help').textContent = bank
            ? bankPrior ? 'Comprovantes anteriores à abertura conciliada, para consulta. Não são novas pendências e não foram marcados como conciliados individualmente.' : bankHistory ? 'Conferências do extrato, com a justificativa e os vínculos registrados.' : 'Abra um comprovante para conferir as ações disponíveis: registrar um vencimento com lote identificado, vincular um lançamento existente ou confirmar que o valor já está incluído no histórico. Se faltarem dados para registrar a operação, mantenha-a pendente.'
            : pending ? 'Abra um evento para conferir e resolver a pendência.' : 'Eventos concluídos ficam disponíveis para consulta e não exigem outra ação.';
        byId('event-pagination').hidden = data.pages <= 1 || stale;
        byId('previous-page').disabled = page <= 1;
        byId('next-page').disabled = page >= data.pages;
        byId('page-label').textContent = `${page} de ${data.pages}`;
        byId('event-count').textContent = empty ? '' : `Mostrando ${(page - 1) * data.page_size + 1}–${Math.min(page * data.page_size, data.count)} de ${data.count} ${bank ? `comprovantes ${bankPrior ? 'anteriores à abertura' : bankHistory ? 'conferidos' : 'a conferir'}` : `eventos ${pending ? 'a revisar' : 'concluídos'}`}.`;
        if (running) poll = setTimeout(() => load(), 3000);
    } catch (error) {
        if (request !== requestNumber) return;
        feedback(error.message, true);
        if (!signature) list.replaceChildren();
        if (error.auth) {
            list.replaceChildren(); byId('event-empty').hidden = true;
            byId('pending-count').textContent = '—'; byId('resolved-count').textContent = '—';
            byId('bank-count').textContent = '—';
            selected.clear(); contexts.clear(); updateSelection();
        }
    } finally { if (request === requestNumber) list.setAttribute('aria-busy', 'false'); }
}
function changeView(view) {
    state.value = view; page = 1; signature = ''; stale = false;
    clearSelection(); feedback('');
    for (const button of document.querySelectorAll('[data-view]')) button.setAttribute('aria-pressed', String(button.dataset.view === view || (['bank_history', 'bank_prior'].includes(view) && button.dataset.view === 'bank')));
    load(true);
}
for (const button of document.querySelectorAll('[data-view]')) button.addEventListener('click', () => changeView(button.dataset.view));
byId('show-history').addEventListener('click', () => changeView('resolved'));
byId('bank-view').addEventListener('change', event => changeView(event.target.value));
byId('auto-link').addEventListener('click', async event => {
    const button = event.currentTarget; button.disabled = true; feedback('');
    try {
        const result = await post(button.dataset.url, {});
        feedback(`${result.events} eventos e ${result.bank_entries} comprovantes vinculados automaticamente. ${result.registered || 0} movimentações registradas com os dados recebidos.${result.registered ? '' : ' Nenhum saldo foi alterado.'}`);
        if (reviewOpen()) { stale = true; byId('event-updates').hidden = false; }
        else await load();
    } catch (error) { feedback(error.message, true); }
    finally { button.disabled = false; }
});
byId('clear-selection').addEventListener('click', clearSelection);
byId('history-job').addEventListener('submit', async event => {
    event.preventDefault(); byId('history-collect').disabled = true; feedback('');
    try { await post(event.currentTarget.action, {}); await load(); }
    catch (error) { feedback(error.message, true); byId('history-collect').disabled = false; }
});
byId('previous-page').addEventListener('click', () => { page--; clearSelection(); load(true); });
byId('next-page').addEventListener('click', () => { page++; clearSelection(); load(true); });
load();

for (const slot of document.querySelectorAll('[data-reconciliation-help]')) {
    const topic = slot.dataset.reconciliationHelp;
    slot.append(helpIcon({ overview: 'Conciliação de investimentos', collect: 'Consulta à fonte', process: 'Processamento dos dados recebidos' }[topic], reconciliationHelp[topic]));
}
document.addEventListener('click', event => { if (openHelp && !openHelp.wrapper.contains(event.target)) openHelp.close(); });
window.addEventListener('resize', () => openHelp?.close());
document.addEventListener('keydown', event => { if (event.key === 'Escape') openHelp?.close(); });
document.addEventListener('scroll', event => {
    if (!openHelp || openHelp.wrapper.contains(event.target)) return;
    if (openHelp.button.matches(':hover') || document.activeElement === openHelp.button) openHelp.show();
    else openHelp.close();
}, true);
