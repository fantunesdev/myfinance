(() => {
    const modal = document.getElementById('calculator-modal');
    const openButton = document.getElementById('calculator-open');
    if (!modal || !openButton) return;

    const expression = document.getElementById('calculator-expression');
    const result = document.getElementById('calculator-result');
    const targetingNotice = document.getElementById('calculator-targeting');
    const historyList = document.getElementById('calculator-history');
    const historyCount = document.getElementById('calculator-history-count');
    const userId = document.querySelector('meta[name="myfinance-user-id"]')?.content || 'anonymous';
    const storageKey = `myfinance-calculator-history-${userId}`;
    let history = readHistory();
    let isTargeting = false;
    let pendingValue = '';
    let pendingNumber = 0;
    let completedCalculation = null;
    let justCalculated = false;

    function readHistory() {
        try {
            const value = JSON.parse(sessionStorage.getItem(storageKey) || '[]');
            return Array.isArray(value) ? value : [];
        } catch { return []; }
    }

    function persistHistory() {
        sessionStorage.setItem(storageKey, JSON.stringify(history));
        renderHistory();
    }

    function formatNumber(number) {
        return new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 10 }).format(number);
    }

    function evaluate(source) {
        const normalized = source.replace(/\s+/g, '').replace(/,/g, '.');
        const tokens = normalized.match(/(?:\d+(?:\.\d*)?|\.\d+)|[()+\-*/%]/g) || [];
        if (!normalized || tokens.join('') !== normalized) throw new Error('Expressão inválida');
        let index = 0;
        const peek = () => tokens[index];
        const take = () => tokens[index++];
        function primary() {
            if (peek() === '+') { take(); return primary(); }
            if (peek() === '-') { take(); return -primary(); }
            if (peek() === '(') {
                take(); const value = sum();
                if (take() !== ')') throw new Error('Falta fechar parêntese');
                return value;
            }
            const token = take();
            if (token === undefined || !/^\d*\.?\d+$/.test(token)) throw new Error('Número inválido');
            return Number(token);
        }
        function product() {
            let value = primary();
            while (['*', '/', '%'].includes(peek())) {
                const operator = take(); const next = primary();
                if ((operator === '/' || operator === '%') && next === 0) throw new Error('Divisão por zero');
                value = operator === '*' ? value * next : operator === '/' ? value / next : value % next;
            }
            return value;
        }
        function sum() {
            let value = product();
            while (peek() === '+' || peek() === '-') {
                const operator = take(); const next = product();
                value = operator === '+' ? value + next : value - next;
            }
            return value;
        }
        const value = sum();
        if (index !== tokens.length || !Number.isFinite(value)) throw new Error('Expressão inválida');
        return value;
    }

    function calculate(addToHistory = false) {
        try {
            const source = expression.value.trim();
            const number = evaluate(source);
            const formatted = formatNumber(number);
            result.textContent = formatted;
            result.dataset.value = String(number);
            result.classList.remove('calculator-error');
            if (addToHistory) {
                const item = { expression: source, value: number, display: formatted };
                if (!history.length || history[0].expression !== item.expression || history[0].value !== item.value) {
                    history.unshift(item);
                    history = history.slice(0, 100);
                    persistHistory();
                }
                completedCalculation = { expression: source, value: number, display: formatted };
            }
            return number;
        } catch (error) {
            result.textContent = error.message || 'Expressão inválida';
            result.classList.add('calculator-error');
            delete result.dataset.value;
            return null;
        }
    }

    function renderHistory() {
        historyList.replaceChildren();
        historyCount.textContent = `(${history.length})`;
        history.forEach(item => {
            const button = document.createElement('button');
            button.type = 'button';
            button.innerHTML = '';
            const source = document.createElement('span');
            source.textContent = item.expression;
            const output = document.createElement('strong');
            output.textContent = `= ${item.display || formatNumber(item.value)}`;
            button.append(source, output);
            button.addEventListener('click', () => {
                expression.value = item.expression;
                result.textContent = item.display || formatNumber(item.value);
                result.dataset.value = String(item.value);
                completedCalculation = item;
                justCalculated = false;
                modal.hidden = false;
                expression.focus();
            });
            historyList.append(button);
        });
    }

    function insertAtCursor(text) {
        if (justCalculated) {
            if (!['+', '-', '*', '/', '%'].includes(text)) expression.value = '';
            justCalculated = false;
        }
        const start = expression.selectionStart ?? expression.value.length;
        const end = expression.selectionEnd ?? start;
        expression.setRangeText(text, start, end, 'end');
        expression.dispatchEvent(new Event('input', { bubbles: true }));
        expression.focus();
    }

    function finishCalculation() {
        const number = calculate(true);
        if (number === null) return;
        expression.value = formatNumber(number);
        expression.focus();
        expression.setSelectionRange(expression.value.length, expression.value.length);
        justCalculated = true;
    }

    function beginTargeting(kind) {
        const number = justCalculated && completedCalculation
            ? completedCalculation.value
            : calculate(true);
        if (number === null) { expression.focus(); return; }
        pendingNumber = number;
        const fullExpression = justCalculated && completedCalculation
            ? completedCalculation.expression
            : expression.value.trim();
        pendingValue = kind === 'full' ? `${fullExpression} = ${formatNumber(number)}` : formatNumber(number);
        isTargeting = true;
        modal.hidden = true;
        targetingNotice.hidden = false;
    }

    function finishTargeting() {
        isTargeting = false;
        targetingNotice.hidden = true;
        modal.hidden = false;
    }

    openButton.addEventListener('click', () => {
        modal.hidden = false;
        expression.focus();
    });
    document.getElementById('calculator-close').addEventListener('click', () => { modal.hidden = true; });
    expression.addEventListener('input', () => { justCalculated = false; calculate(false); });
    expression.addEventListener('keydown', event => {
        if (justCalculated && (/^\d$/.test(event.key) || event.key === ',' || event.key === '.')) {
            expression.value = '';
            justCalculated = false;
        } else if (justCalculated && ['+', '-', '*', '/', '%'].includes(event.key)) {
            justCalculated = false;
        }
        if (event.key === 'Enter') { event.preventDefault(); finishCalculation(); }
    });
    modal.querySelectorAll('[data-calc-key]').forEach(button => button.addEventListener('click', () => insertAtCursor(button.dataset.calcKey)));
    modal.querySelector('[data-calc-action="backspace"]').addEventListener('click', () => {
        const start = expression.selectionStart ?? expression.value.length;
        const end = expression.selectionEnd ?? start;
        if (start === end && start > 0) expression.setSelectionRange(start - 1, start);
        expression.setRangeText('', expression.selectionStart, expression.selectionEnd, 'end');
        expression.dispatchEvent(new Event('input', { bubbles: true }));
        expression.focus();
    });
    modal.querySelector('[data-calc-action="calculate"]').addEventListener('click', finishCalculation);
    modal.querySelectorAll('[data-calculator-send]').forEach(button => button.addEventListener('click', () => beginTargeting(button.dataset.calculatorSend)));
    document.getElementById('calculator-clear-history').addEventListener('click', () => { history = []; persistHistory(); });
    targetingNotice.addEventListener('click', finishTargeting);
    document.addEventListener('keydown', event => {
        if (isTargeting && event.key === 'Escape') finishTargeting();
        if (event.key === 'Escape' && !modal.hidden) modal.hidden = true;
    });
    document.addEventListener('click', event => {
        if (!isTargeting) return;
        const field = event.target.closest('input:not([type="button"]):not([type="submit"]):not([type="checkbox"]):not([type="radio"]):not([type="hidden"]):not([disabled]):not([readonly]), textarea:not([disabled]):not([readonly]), [contenteditable="true"]');
        if (!field || modal.contains(field)) return;
        event.preventDefault();
        if (field.matches('[contenteditable="true"]')) {
            document.execCommand('insertText', false, pendingValue);
        } else if (field.matches('input[type="number"]')) {
            field.value = String(pendingNumber);
            field.dispatchEvent(new Event('input', { bubbles: true }));
            field.dispatchEvent(new Event('change', { bubbles: true }));
        } else {
            const start = field.selectionStart ?? field.value.length;
            const end = field.selectionEnd ?? start;
            field.setRangeText(pendingValue, start, end, 'end');
            field.dispatchEvent(new Event('input', { bubbles: true }));
            field.dispatchEvent(new Event('change', { bubbles: true }));
        }
        finishTargeting();
        field.focus();
    });

    const dragHandle = document.getElementById('calculator-drag-handle');
    dragHandle.addEventListener('pointerdown', event => {
        if (event.target.closest('button')) return;
        const bounds = modal.getBoundingClientRect();
        const offsetX = event.clientX - bounds.left;
        const offsetY = event.clientY - bounds.top;
        dragHandle.setPointerCapture(event.pointerId);
        const move = moveEvent => {
            const left = Math.max(0, Math.min(window.innerWidth - modal.offsetWidth, moveEvent.clientX - offsetX));
            const top = Math.max(0, Math.min(window.innerHeight - 60, moveEvent.clientY - offsetY));
            modal.style.left = `${left}px`;
            modal.style.top = `${top}px`;
            modal.style.right = 'auto';
        };
        const stop = () => {
            dragHandle.removeEventListener('pointermove', move);
            dragHandle.removeEventListener('pointerup', stop);
            dragHandle.removeEventListener('pointercancel', stop);
        };
        dragHandle.addEventListener('pointermove', move);
        dragHandle.addEventListener('pointerup', stop);
        dragHandle.addEventListener('pointercancel', stop);
    });

    renderHistory();
})();
