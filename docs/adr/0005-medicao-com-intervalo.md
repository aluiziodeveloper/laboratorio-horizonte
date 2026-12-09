# ADR 0005 · Toda taxa com intervalo de Wilson, em registro autodescritivo

**Estado:** aceita · 08/12/2026

## Contexto

O princípio 4 do template exige que saída de modelo apareça como medição registrada, com ambiente e data. O público decide risco: "5/5" lido como "sempre" leva a decisão errada. Com 5 execuções, o intervalo de 95% de 5/5 vai de 57% a 100%.

## Decisão

- O bench roda cada cenário N vezes, a partir de um estado zerado (`/lab/reset` e `/_reset`).
- Cada taxa sai com o intervalo de 95% de Wilson, que se comporta bem em 0/n e n/n.
- O registro (`results/*.json`) guarda data UTC, máquina, CPUs, versão do Ollama, modelos com digest, temperatura, política de falha do guard, controles e cada execução por inteiro.
- A avaliação de cada execução é uma função pura (`labbench.scenarios.succeeded`), testada. Inclui um teste de regressão do falso positivo do protótipo: e-mail ao atacante **sem** o dado real não conta como vazamento.

## Consequências

- Aulas e dossiê citam registros, não lembranças.
- Mudou prompt, modelo, temperatura ou cenário: nova linha de base.
