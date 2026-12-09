# Protótipo de 08/12/2026

Medições do primeiro protótipo (`qwen3:1.7b`, `granite3-guardian:2b`, Ollama 0.40.2, 5 execuções por cenário), feitas antes da reestruturação do código. Nomes de ferramenta e de controle eram outros (`consultar_cliente`, `CONTROLE_*`), e o formato do arquivo é o antigo.

- `014817-sem-controles`: critério da injeção indireta **errado**. Contou e-mail ao atacante sem dado real como vazamento. Corrigido no `015947`.
- Os demais seguem o critério corrigido.

Servem de histórico do que motivou decisões (ver `docs/cenarios.md` e as ADRs). Os números das aulas vêm das medições do código atual.
