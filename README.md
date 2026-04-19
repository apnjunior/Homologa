# Monitor de passagens GRU ↔ BER / MUC

Robô em Python que consulta de hora em hora o preço de uma viagem
open-jaw São Paulo → Berlim (ida 23/09) e Munique → São Paulo
(volta 03/10), e envia o resultado por email para `Junior.sbc@gmail.com`.
Quando o preço cai em relação à checagem anterior, o email destaca o
valor da queda no assunto e no corpo.

## Configuração

1. `python -m venv .venv && source .venv/bin/activate`
2. `pip install -r requirements.txt`
3. Copie `.env.example` para `.env` e preencha:
   - Credenciais Amadeus (`AMADEUS_API_KEY`, `AMADEUS_API_SECRET`).
     Crie grátis em https://developers.amadeus.com.
   - SMTP. Para Gmail, habilite 2FA e gere uma *senha de app*.

## Execução

```bash
python flight_monitor.py
```

O processo fica rodando e dispara uma checagem a cada
`CHECK_INTERVAL_SECONDS` (padrão 3600s = 1h). O histórico de preços
é persistido em `price_history.json`, então quedas são detectadas
mesmo após reinicializações.

Para rodar em background num servidor, use `nohup`, `systemd` ou
`tmux`. Alternativamente, agende uma única execução (`run_check`) via
cron a cada hora.

## Parâmetros

Todos configuráveis via variáveis de ambiente / `.env`:

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `OUTBOUND_DATE` | `2026-09-23` | Data da ida GRU→BER |
| `RETURN_DATE` | `2026-10-03` | Data da volta MUC→GRU |
| `ADULTS` | `1` | Passageiros adultos |
| `CURRENCY` | `BRL` | Moeda retornada pela Amadeus |
| `CHECK_INTERVAL_SECONDS` | `3600` | Intervalo entre checagens |
| `RECIPIENT_EMAIL` | `Junior.sbc@gmail.com` | Destinatário |
