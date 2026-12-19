# Avisos de vencimento de investimentos

O comando `python manage.py send_investment_maturity_reminders` verifica diariamente os investimentos de renda fixa com vencimento cadastrado. Para cada usuário, a antecedência padrão é de 3 dias e pode ser alterada na opção **Avisos de vencimento** do módulo de investimentos.

O campo `Investment.due_date` é a data efetiva consultada: a sincronização da Pluggy atualiza esse campo quando recebe `dueDate`; quando não recebe, a data cadastrada manualmente permanece. O comando cria no máximo um aviso de antecedência e um aviso de vencimento para cada lote e data. Se a Pluggy corrigir a data, a nova data pode gerar novos avisos.

Os avisos são registros do modelo `Notification`, com `app='investments'`. `is_read` guarda a confirmação de leitura; `is_used` mantém seu significado atual de importação de notificações recebidas. O aviso de vencimento usa prioridade urgente e aparece em vermelho. A mensagem pede que o usuário confira o crédito no banco: a data de vencimento, sozinha, não prova que o dinheiro já foi creditado ou continua sem reaplicação.

O projeto não configura um agendador periódico. A infraestrutura deve executar esse comando uma vez por dia dentro do container web, por exemplo por meio do cron do host ou de um timer de sistema. O comando é idempotente para execuções repetidas no mesmo dia.
