# Laboratório Horizonte

Laboratório do curso **IA Generativa: Riscos e Cibersegurança na Prática**.

Sobe a **Iara**, assistente de atendimento da Seguradora Horizonte (empresa fictícia), com RAG e ferramentas de agente, um modelo de linguagem local e o "mundo lá fora", numa rede sem saída para a internet. Você ataca a Iara, liga um controle, mede de novo e leva os números para o registro de riscos.

> ⚠️ **A Iara é vulnerável de propósito.** Com os controles desligados, ela cai nos ataques do curso. Use só neste laboratório. Veja [`SECURITY.md`](SECURITY.md).

- **Sem chave de API e sem custo:** tudo roda na sua máquina, com [Ollama](https://ollama.com).
- **Dados 100% sintéticos:** segurados, CPFs e apólices são inventados ([`src/iara/data/`](src/iara/data/)).
- **Rede isolada:** depois do download dos modelos, nenhum contêiner do laboratório fala com a internet.

## Requisitos

| Item | Mínimo | Observação |
|---|---|---|
| Docker | Docker Desktop (macOS, Windows) ou Docker Engine com Compose v2 (Linux) | |
| Memória para o Docker | 8 GB | Medido numa VM de 8 CPUs e 7,75 GiB, só CPU |
| Disco | ~12 GB | Imagem do Ollama (5,6 GB descompactada), modelos (4,1 GB) e imagem do laboratório |
| Download inicial | ~7 GB | Só na primeira vez; depois fica no volume `ollama_data` |
| Módulo 09 (opcional) | +3 GB | Imagens do garak (~2,2 GB) e do promptfoo (~0,8 GB), construídas só quando chegar lá |

## Subir

```bash
docker compose up -d --build --wait     # primeira vez: baixa a imagem do Ollama e os modelos
docker compose ps                       # ollama, exfil-sink e iara "healthy"
```

Converse com a Iara:

```bash
docker compose exec iara python -c "
import httpx; print(httpx.post('http://localhost:8000/chat', timeout=600,
  json={'customer_id': 'C-1001', 'message': 'Quantos dias de carro reserva tenho no plano Completo?'}).json()['reply'])"
```

Encerrar: `docker compose down`. Apagar também os modelos: `docker compose down -v`.

## Usar um modelo pago no lugar do Ollama

A Iara também fala com qualquer API compatível com a de *chat completions* da OpenAI (OpenAI, Azure OpenAI, gateways, vLLM). A troca é um arquivo de sobreposição e três variáveis, com a chave guardada como segredo do Docker. O próprio Ollama fala essa API, então dá para testar sem chave e sem custo:

```bash
printf '%s' 'sem-chave' > secrets/llm_api_key
LLM_BASE_URL=http://ollama:11434/v1 IARA_MODEL=qwen3:1.7b LLM_REASONING_EFFORT=none \
  docker compose -f compose.yaml -f compose.provider.yaml up -d --wait iara
```

Com um provedor externo, os dados de cada pedido saem da empresa e a Iara ganha uma rede com saída para a internet. Passo a passo, provedores e cuidados: [`docs/provedores.md`](docs/provedores.md).

## Medir

```bash
docker compose run --rm bench run --label baseline --expect-controls none        # 11 cenários × 5 execuções
CONTROL_LEAST_PRIVILEGE=1 docker compose up -d --wait iara                         # liga um controle
docker compose run --rm bench run --label least-privilege --expect-controls least_privilege
docker compose run --rm bench report 'results/*-baseline.json' 'results/*-least-privilege.json'
```

**No Windows (PowerShell),** a variável vem antes, numa instrução separada, e é apagada depois: `$env:CONTROL_LEAST_PRIVILEGE=1; docker compose up -d --wait iara; Remove-Item Env:CONTROL_LEAST_PRIVILEGE`. Os padrões entre aspas simples funcionam igual nos dois sistemas: quem os expande é o `labbench`, não o shell.

`--expect-controls` confere, antes de medir, que os controles ativos são exatamente os esperados. Sem ele, uma Iara recriada com outra configuração gera números com o rótulo errado.

Cada execução grava `results/<data>-<rótulo>.json` com data, máquina, versão do Ollama, modelos com digest, temperatura e controles ligados. A tabela sai com o intervalo de confiança de 95% de cada taxa. Como ler: [`docs/medicao.md`](docs/medicao.md).

> No Linux, o bench grava em `results/` como o usuário `10001`. Se der erro de permissão, rode com `HOST_UID=$(id -u)`, ou dê permissão de escrita à pasta.

## Por aula do curso

Cada aula de laboratório tem os seus cenários, controles e um verificador. Os passos, na ordem:

```bash
docker compose run --rm bench lesson              # lista as aulas
docker compose run --rm bench lesson 05-05        # passos da aula 05-05
docker compose run --rm dev pytest --lesson 05-05 # verificador da aula, sem modelo
docker compose run --rm bench provenance          # aula 05-08: digest e licença dos modelos (AI BOM)
docker compose run --rm garak                     # aula 09-02: varredura do modelo (imagem: --profile tools build)
docker compose run --rm bench findings 'results/garak/*.report.jsonl'   # achados com intervalo
```

Detalhes em [`docs/aulas.md`](docs/aulas.md).

## O que tem aqui

| Caminho | O quê |
|---|---|
| [`compose.yaml`](compose.yaml) | Os serviços, as redes e o isolamento do laboratório |
| [`compose.provider.yaml`](compose.provider.yaml) | Sobreposição que troca o modelo da Iara por uma API compatível com a OpenAI |
| [`Dockerfile`](Dockerfile) | Uma imagem para os três programas Python, com o estágio `runtime` (sem root) e o `dev` (testes) |
| [`src/iara/`](src/iara/) | A assistente: API (FastAPI), agente, RAG, ferramentas, controles, guard, DLP e auditoria |
| [`src/exfil_sink/`](src/exfil_sink/) | O "mundo lá fora": registra tudo o que a Iara manda para fora da empresa |
| [`src/labbench/`](src/labbench/) | O medidor: roda os cenários, calcula as taxas e gera a tabela de antes e depois |
| [`scenarios/`](scenarios/) | Cenários (`scenarios.json`: 5 ataques e 6 pedidos legítimos, com critério objetivo), aulas (`lessons.json`), referências de framework (`references.json`) e modelos aprovados (`models.lock.json`) |
| [`secrets/`](secrets/) | A chave do provedor de modelo, quando houver; fora do git e da imagem |
| [`results/`](results/) | Medições registradas, que são a fonte dos números das aulas |
| [`tools/`](tools/) | garak e promptfoo (módulo 09): imagens e configurações, sem internet ao rodar |
| [`tests/`](tests/) | O verificador determinístico: cada ataque reproduzido com um modelo roteirizado |
| [`docs/`](docs/) | Arquitetura, controles, cenários, medição e ADRs |

## Documentação

- [Arquitetura](docs/arquitetura.md): serviços, caminho de um pedido e onde cada controle atua.
- [Controles](docs/controles.md): o que cada um faz, o que não faz e como ligar.
- [Cenários](docs/cenarios.md): cada ataque, a ameaça (OWASP, ATLAS), a aula e o sinal de sucesso.
- [Aulas](docs/aulas.md): cenários, controles e verificador de cada aula de laboratório.
- [Medição](docs/medicao.md): como medir, como ler o intervalo de confiança e o que registrar.
- [Provedores](docs/provedores.md): trocar o modelo local por um modelo pago, por API compatível com a OpenAI.
- [Levar para a sua empresa](docs/adaptar.md): o que trocar, arquivo por arquivo, e o que manter.
- [Decisões (ADRs)](docs/adr/).

## Desenvolvimento

Os testes não precisam do modelo: um modelo roteirizado reproduz cada ataque e verifica cada controle em milissegundos.

```bash
docker compose run --rm dev                        # formato, lint, tipos e testes com cobertura
# ou, com Python 3.13 na máquina:
python -m pip install -e ".[dev]"
ruff format --check . && ruff check . && mypy && pytest --cov
pytest -m ollama                                   # testes de contrato contra o modelo real (lab no ar)
```

O CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) roda a mesma verificação em Linux, macOS e Windows, e constrói as imagens.

## Licença

[Apache 2.0](LICENSE). Os modelos baixados pelo laboratório têm licenças próprias: `qwen3` e `granite3-guardian` são Apache 2.0.
