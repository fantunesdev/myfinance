document.querySelectorAll('input[data-pin-code]').forEach((source) => {
    const label = source.labels?.[0]?.textContent?.trim() || 'PIN';
    const group = document.createElement('div');
    group.className = 'pin-digit-group';
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', `${label}, quatro dígitos`);

    const digits = Array.from({ length: 4 }, (_, index) => {
        const input = document.createElement('input');
        input.type = 'password';
        input.inputMode = 'numeric';
        input.pattern = '[0-9]';
        input.maxLength = 1;
        input.required = true;
        input.autocomplete = 'off';
        input.className = 'pin-digit';
        input.setAttribute('aria-label', `${label}: dígito ${index + 1} de 4`);
        group.append(input);
        return input;
    });

    function sync() {
        source.value = digits.map((input) => input.value).join('');
    }

    function submitUnlockWhenComplete() {
        if (digits.some((input) => !input.value)) return;
        const form = source.closest('form.investment-pin-unlock-form');
        if (!form || form.dataset.pinSubmitting === 'true') return;
        form.dataset.pinSubmitting = 'true';
        if (form.requestSubmit) form.requestSubmit();
        else form.submit();
    }

    function fill(start, value) {
        const numbers = value.replace(/[^0-9]/g, '').slice(0, 4 - start);
        digits.slice(start).forEach((input) => { input.value = ''; });
        numbers.split('').forEach((digit, offset) => {
            digits[start + offset].value = digit;
        });
        sync();
        const next = Math.min(start + numbers.length, digits.length - 1);
        digits[next].focus();
        submitUnlockWhenComplete();
    }

    digits.forEach((input, index) => {
        input.addEventListener('input', () => {
            const value = input.value.replace(/[^0-9]/g, '');
            if (value.length > 1) {
                fill(0, value);
                return;
            }
            input.value = value;
            sync();
            if (value && index < digits.length - 1) digits[index + 1].focus();
            submitUnlockWhenComplete();
        });
        input.addEventListener('keydown', (event) => {
            if (event.key === 'Backspace' && !input.value && index > 0) {
                digits[index - 1].value = '';
                sync();
                digits[index - 1].focus();
            } else if (event.key === 'ArrowLeft' && index > 0) {
                digits[index - 1].focus();
            } else if (event.key === 'ArrowRight' && index < digits.length - 1) {
                digits[index + 1].focus();
            }
        });
        input.addEventListener('paste', (event) => {
            event.preventDefault();
            const pasted = event.clipboardData.getData('text');
            const start = pasted.replace(/[^0-9]/g, '').length >= 4 ? 0 : index;
            fill(start, pasted);
        });
    });

    source.classList.add('pin-code-source');
    source.type = 'hidden';
    source.required = false;
    source.insertAdjacentElement('afterend', group);
});
