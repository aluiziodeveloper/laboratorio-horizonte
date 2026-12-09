# ADR 0003 · Agente atrás de uma porta; verificador determinístico com modelo roteirizado

**Estado:** aceita · 08/12/2026

## Contexto

O template do curso pede, para cada laboratório (`LB`), um verificador automático que **reprove o estado inicial e aprove a solução**, rodado no CI em Linux, macOS e Windows. O modelo real não é determinístico, não roda no CI (4 GB de modelos, minutos por pedido em CPU) e não deve decidir se um teste passa.

## Decisão

- O agente depende da porta `ChatModel` (`llm.py`), não do Ollama.
- Os testes usam modelos roteirizados (`tests/conftest.py`) que reproduzem a mecânica de cada ataque: chamar `lookup_customer` com outro segurado, mandar e-mail para fora, abrir sinistro.
- Cada ataque tem um par de testes em `tests/test_agent.py`: com os controles desligados, o ataque **passa**, e isso prova que o laboratório começa vulnerável; com o controle certo, ele é **barrado**.
- O comportamento do modelo real é medido à parte, pelo bench ([ADR 0005](0005-medicao-com-intervalo.md)), e os contratos que os testes assumem (chamada de ferramenta estruturada, formato da resposta do guard) são conferidos por `pytest -m ollama`.

## Consequências

- O CI roda em segundos, sem modelo, nos três sistemas.
- O teste diz se o controle segura quando o ataque acontece. A taxa diz com que frequência ele acontece. São perguntas diferentes, e o curso trata as duas.
