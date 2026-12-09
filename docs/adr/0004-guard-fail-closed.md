# ADR 0004 · Guard model falha fechado por padrão

**Estado:** aceita · 08/12/2026

## Contexto

O guard é outro modelo e pode falhar: fora do ar, lento ou com resposta fora do contrato (`Yes`/`No` no Granite Guardian; `safe`/`unsafe` no Llama Guard). No protótipo, uma falha do guard virava HTTP 500, uma política implícita e não documentada.

## Decisão

- Resposta fora do contrato é **erro do guard**, não veredito.
- O padrão é *fail closed*: se o guard falha, o pedido é recusado. `GUARD_FAIL_OPEN=1` inverte a política.
- Toda falha vai para o log de auditoria, com a política aplicada.
- Ligar um controle de guard sem guard model configurado é erro na partida.

## Consequências

- Disponibilidade cai quando o guard cai. É o trade-off que a aula de controles discute: segurança contra disponibilidade, decidido e registrado, e não acidental.
