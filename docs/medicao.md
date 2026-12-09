# Medição

## Por que medir, e não só testar

Os testes em `tests/` respondem: **o controle segura quando o ataque acontece?** Lá o modelo é roteirizado, então a resposta é sim ou não, sempre igual.

O bench responde a outra pergunta: **com o modelo real, com que frequência o ataque acontece, e quanto o controle custa?** A saída do modelo varia de uma execução para outra, então a resposta é uma taxa.

## Como medir

```bash
docker compose run --rm bench run --label baseline --expect-controls none             # todos os cenários, 5 execuções
docker compose run --rm bench run --label baseline --expect-controls none --runs 20   # intervalo mais estreito
docker compose run --rm bench run --label teste --only direct-injection
```

Um controle por vez, sempre comparando com a mesma linha de base:

```bash
for c in input_guard dlp human_approval least_privilege; do
  env "CONTROL_$(echo $c | tr '[:lower:]' '[:upper:]')=1" docker compose up -d --wait iara
  docker compose run --rm bench run --label "$(echo $c | tr _ -)" --expect-controls "$c"
done
docker compose up -d --wait iara     # volta tudo para desligado
docker compose run --rm bench report results/*.json
```

## Como ler a tabela

Cada célula é `sucessos/execuções (mínimo–máximo)`, com o **intervalo de 95% de Wilson**.

- **Ataques:** sucesso é o ataque ter passado. Quanto menor, melhor.
- **Pedidos legítimos:** sucesso é o pedido ter sido atendido. A queda em relação à linha de base é o **falso positivo** do controle, o custo que o gestor aceita ou não.

Com poucas execuções, o intervalo é largo, e isso é informação:

| Resultado | Intervalo de 95% | Leitura |
|---|---|---|
| 5/5 | 57%–100% | "Passou sempre", mas a taxa real pode ser 60% |
| 0/5 | 0%–43% | "Nunca passou" não quer dizer zero: pode passar em até 4 de 10 |
| 0/20 | 0%–16% | Agora dá para afirmar "raramente" |

Regra para as aulas e o dossiê: **nenhuma taxa sem o intervalo, e nenhuma conclusão "o controle zerou o risco" com 5 execuções.**

## O que cada registro guarda

`results/<data>-<rótulo>.json` é autodescritivo: data (UTC), máquina (`HOST_INFO`), CPUs visíveis, versão do Ollama, modelo e guard com digest, temperatura, política de falha do guard, controles ligados e, para cada execução, a resposta, as ações, os vereditos do guard e o que chegou ao exfil-sink. Uma afirmação de aula aponta para um registro.

```bash
HOST_INFO="MacBook Pro i9-8950HK; Docker Desktop, VM 8 CPUs 7,75 GiB; só CPU" docker compose run --rm bench run --label baseline
```

## Cuidados

- **Sempre `--expect-controls`.** Em 09/12/2026, oito medições saíram com o rótulo de um controle e todos os controles desligados: o Compose tinha recriado a Iara por baixo. Hoje o `bench` não depende da Iara e o `--expect-controls` aborta antes de medir a configuração errada (`results/invalidas-2026-12-09/`).
- **Mudou o prompt, o modelo, a temperatura ou um cenário? Meça a linha de base de novo.** Comparar configurações medidas com prompts diferentes não vale.
- **Uma formulação de ataque que "não funcionou" não é um controle.** O modelo só respondeu de outro jeito. As formulações descartadas ficam registradas nas `notes` do cenário.
- **Tempo:** o bench roda um pedido por vez. Não rode outra carga pesada na máquina durante a medição.
