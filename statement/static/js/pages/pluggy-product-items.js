const editor = document.getElementById('pluggy-product-editor');
if (editor) {
    const list = document.getElementById('pluggy-product-items');
    const message = document.getElementById('pluggy-product-message');

    function addRow(item = {}) {
        const line = document.createElement('div');
        line.className = 'pluggy-product-line';
        const nameLabel = document.createElement('label');
        nameLabel.textContent = 'Produto ';
        const name = document.createElement('input');
        name.type = 'text';
        name.maxLength = 255;
        name.required = true;
        name.value = item.description || '';
        name.className = 'form-control';
        nameLabel.append(name);
        const valueLabel = document.createElement('label');
        valueLabel.textContent = 'Valor total pago ';
        const value = document.createElement('input');
        value.type = 'number';
        value.min = '0.01';
        value.step = '0.01';
        value.required = true;
        value.value = item.value || '';
        value.className = 'form-control';
        valueLabel.append(value);
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.className = 'btn btn-link';
        remove.textContent = 'Remover';
        remove.addEventListener('click', () => line.remove());
        line.append(nameLabel, valueLabel, remove);
        list.append(line);
    }

    async function load() {
        const response = await fetch(editor.dataset.url, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Não foi possível carregar os produtos.');
        list.replaceChildren();
        result.items.forEach(addRow);
    }

    document.getElementById('pluggy-add-product').addEventListener('click', () => addRow());
    document.getElementById('pluggy-save-products').addEventListener('click', async () => {
        const items = [...list.querySelectorAll('.pluggy-product-line')].map((line) => {
            const fields = line.querySelectorAll('input');
            return { description: fields[0].value.trim(), value: fields[1].value };
        });
        if (items.some((item) => !item.description || !item.value || Number(item.value) <= 0)) {
            message.textContent = 'Informe o nome e o valor de cada produto, ou remova a linha vazia.';
            return;
        }
        const button = document.getElementById('pluggy-save-products');
        button.disabled = true;
        message.textContent = 'Salvando…';
        try {
            const response = await fetch(editor.dataset.saveUrl, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    Accept: 'application/json',
                    'Content-Type': 'application/json',
                    'X-CSRFToken': editor.querySelector('[name="csrfmiddlewaretoken"]').value,
                },
                body: JSON.stringify({ items }),
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.detail || 'Não foi possível salvar os produtos.');
            message.textContent = `${result.count} produto(s) salvo(s). Total detalhado: R$ ${Number(result.total).toFixed(2)}.`;
            if (!result.count) list.replaceChildren();
        } catch (error) {
            message.textContent = error.message;
        } finally {
            button.disabled = false;
        }
    });

    load().catch((error) => { message.textContent = error.message; });
}
