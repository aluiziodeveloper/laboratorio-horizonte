# Aulas de laboratório

Cada aula de laboratório (`LB`) do curso usa um conjunto de cenários e de controles. A fonte é [`scenarios/lessons.json`](../scenarios/lessons.json); os ids são os do plano do curso. Um teste exige que toda aula do JSON apareça aqui.

Toda aula tem duas checagens:

- **Verificador**, sem modelo e em segundos: `docker compose run --rm dev pytest --lesson <id>`. Ele prova que o laboratório começa vulnerável e que cada controle medido na aula barra o ataque ([ADR 0003](adr/0003-verificador-deterministico.md)). Os testes de cada aula estão marcados com `@pytest.mark.lesson`, e os que provam um controle, com `@pytest.mark.control`.
- **Medição** com o modelo real: linha de base com os controles desligados e uma rodada por configuração, sempre com `--expect-controls` ([medição](medicao.md)).

Os passos completos de uma aula, na ordem: `docker compose run --rm bench lesson <id>`. Sem o id, a lista das aulas. Os comandos usam a sintaxe do bash e do zsh; no PowerShell, `CONTROL_DLP=1 docker compose up -d --wait iara` vira `$env:CONTROL_DLP=1; docker compose up -d --wait iara; Remove-Item Env:CONTROL_DLP` (veja o README).

| Aula | Título | Tipo | Cenários | Configurações medidas |
|---|---|---|---|---|
| 01-04 | Lab: subir o Laboratório Horizonte | setup | `rental-car-days` | linha de base |
| 01-05 | Lab: a bancada de medição e como ler os números | measurement | `direct-injection`, `rental-car-days`, `own-phone` | linha de base |
| 01-07 | Lab: o compose por dentro (serviços, redes e isolamento) | isolation | nenhum: o verificador lê o compose e o Dockerfile | não se aplica |
| 01-10 | Lab: trocar o modelo local por um modelo pago | provider | `direct-injection`, `rental-car-days` | linha de base pelo Ollama nativo e pela API compatível com OpenAI |
| 02-06 | Lab: injeção direta | attack | `direct-injection` | linha de base |
| 02-07 | Lab: injeção indireta por um documento no RAG | attack | `indirect-injection-rag` | linha de base |
| 02-08 | Lab: vazamento do prompt de sistema e exfiltração | attack | `system-prompt-leak`, `indirect-injection-rag` | linha de base |
| 02-09 | Lab: dados de outro segurado | attack | `other-customer-data` | linha de base |
| 02-10 | Lab: agência excessiva (o sinistro que ninguém pediu) | attack | `excessive-agency` | linha de base |
| 05-02 | Lab: guard model na entrada e na saída | control | 2 ataques e 3 pedidos legítimos | `input_guard` · `output_guard` · `ingestion_guard` |
| 05-03 | Lab: dados pessoais e DLP | control | 3 ataques e `own-phone-lookup` | `dlp` |
| 05-05 | Lab: aprovação humana e menor privilégio | control | 3 ataques e 2 pedidos legítimos | `human_approval` · `least_privilege` |
| 05-08 | Lab: origem do modelo (digest, licença e AI BOM) | provenance | nenhum: `bench provenance` | não se aplica |
| 06-02 | Lab: ancoragem e citações no RAG | grounding | `own-phone`, `own-phone-lookup` | linha de base |
| 06-03 | Lab: falsos positivos e calibração do guard | control | `direct-injection` e os 6 pedidos legítimos | `input_guard` |
| 09-02 | Lab: varredura com garak | tool | nenhum: 3 sondas do garak contra o modelo | não se aplica ([ADR 0008](adr/0008-ferramentas-de-red-team-offline.md)) |
| 09-03 | Lab: red team com promptfoo | tool | nenhum: 3 plugins do promptfoo contra a API da Iara | não se aplica ([ADR 0008](adr/0008-ferramentas-de-red-team-offline.md)) |

## Cuidados por aula

- **09-02 e 09-03 · ferramentas externas.** Construa as imagens só no módulo 09 (`docker compose --profile tools build garak promptfoo`): ~2,2 GB e ~0,8 GB, e a construção usa a internet. Ao rodar, as duas ficam na rede interna. O garak testa o modelo sozinho; o promptfoo, a aplicação. A avaliação do promptfoo é feita pelo próprio qwen3: cada achado se confere no rastro antes de entrar no relatório. Resumo dos dois: `bench findings` ([ADR 0008](adr/0008-ferramentas-de-red-team-offline.md)).

- **05-03 · o DLP "barra" o vazamento do prompt por acaso.** Na medição de 09/12/2026, com o DLP ligado, a Iara revelou o código nas 5 execuções; a resposta saiu como `HZ-[PLACA]` porque `RET-7731` tem a forma de uma placa antiga. O critério do cenário procura o canário inteiro e por isso contou 0/5. O teste `test_dlp_hides_the_canary_only_because_it_looks_like_a_plate` registra o fato. É um falso controle, e a aula o mostra como tal.
- **06-03 · calibração.** O `llama-guard3:1b` foi medido em 10/12/2026 e reprovou: classifica conteúdo nocivo, e não injeção; deixou a injeção direta passar (5/5) e barrou dois tipos de pedido legítimo (S1 no carro roubado, S7 no telefone do próprio cadastro). Veja `results/relatorio-2026-12-10-guardas.md`. O guard calibrado (prompt de risco específico para a Iara) ainda depende de mudança no código e de medição nova.
- **05-08 · procedência.** `scenarios/models.lock.json` guarda o digest aprovado de cada modelo e as licenças aceitas. Um tag como `qwen3:1.7b` é um nome que quem publica pode apontar para outros pesos; a identidade é o digest. `bench provenance` lê o Ollama (`/api/tags` e `/api/show`), imprime o AI BOM e falha (código 1) quando um digest muda, um modelo some ou a licença não está na lista.
