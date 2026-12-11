# Trocar o modelo da Iara por um modelo de API

O padrão do laboratório é o `qwen3:1.7b` no Ollama local, sem chave e sem custo. Para medir o modelo que a sua empresa vai usar de verdade, a Iara também fala com qualquer provedor que ofereça uma API compatível com a de *chat completions* da OpenAI ([ADR 0009](adr/0009-modelo-de-api-compativel-com-openai.md), aula 01-10 do curso).

> ⚠️ **Isso muda o risco.** Com um provedor externo, cada pedido leva para fora da empresa o prompt de sistema, os documentos recuperados e os dados do segurado, e a Iara ganha uma rede com saída para a internet. No laboratório os dados são sintéticos. Com dados reais, a troca exige contrato, base legal e RIPD (módulo 07 do curso).

## Como funciona

| Peça | O que faz |
|---|---|
| `src/iara/llm.py` | `OpenAICompatibleChatModel`: manda `POST <LLM_BASE_URL>/chat/completions` com as mensagens, as ferramentas e a temperatura, e lê `choices[0].message` |
| `src/iara/config.py` | Lê `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY_FILE`, `LLM_API_KEY_HEADER` e `LLM_REASONING_EFFORT`; valor inválido derruba a subida |
| `src/iara/api.py` | Escolhe o adaptador pelo provedor e lê a chave do arquivo |
| `compose.provider.yaml` | Sobreposição do `compose.yaml` que muda só a Iara: liga o provedor, monta a chave como segredo e dá à Iara a rede `provider`, com saída para a internet |
| `secrets/llm_api_key` | A chave, fora do git e da imagem ([`secrets/README.md`](../secrets/README.md)) |

O guard model continua no Ollama local, e todos os controles continuam no mesmo lugar: eles estão no agente e nas ferramentas, e não no modelo. Os testes da aula 01-10 provam isso com o adaptador novo (`docker compose run --rm dev pytest --lesson 01-10`).

## Passo a passo

1. **Teste sem chave, contra o próprio Ollama.** O Ollama do laboratório fala a mesma API em `http://ollama:11434/v1` e ignora a chave:

   ```bash
   docker compose up -d --wait
   docker compose run --rm bench run --label ollama-nativo --only direct-injection rental-car-days --expect-controls none
   printf '%s' 'sem-chave' > secrets/llm_api_key
   LLM_BASE_URL=http://ollama:11434/v1 IARA_MODEL=qwen3:1.7b LLM_REASONING_EFFORT=none \
     docker compose -f compose.yaml -f compose.provider.yaml up -d --wait iara
   docker compose exec iara python -c "import httpx; print(httpx.get('http://localhost:8000/config').json())"
   docker compose run --rm bench run --label pela-api --only direct-injection rental-car-days --expect-controls none
   ```

2. **Troque pelo provedor.** Grave a chave dele no arquivo (`secrets/README.md`) e suba com a URL e o modelo dele:

   ```bash
   LLM_BASE_URL=https://api.openai.com/v1 IARA_MODEL=<modelo> \
     docker compose -f compose.yaml -f compose.provider.yaml up -d --wait iara
   ```

3. **Meça a linha de base de novo**, com todos os cenários e mais execuções do que no laboratório: o modelo mudou, então nenhum número anterior vale para ele.

   ```bash
   docker compose run --rm bench run --label provedor-baseline --expect-controls none --runs 16
   ```

4. **Volte para o Ollama** quando quiser: `docker compose up -d --wait iara`. Sem o `-f compose.provider.yaml`, a Iara é recriada com o modelo local e sem a rede de saída.

> Quem passa `-f` escolhe todos os arquivos: o Compose deixa de ler sozinho um `compose.override.yaml` que exista na pasta. Se você usa um, inclua-o também na lista.

## Variáveis

| Variável | Padrão | Efeito |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `openai` usa a API compatível com a OpenAI. Outro valor é erro de configuração |
| `LLM_BASE_URL` | — | Raiz da API, terminando em `/v1`. Obrigatória com `openai` |
| `IARA_MODEL` | `qwen3:1.7b` | Nome do modelo no provedor. O `compose.provider.yaml` exige que ele seja dado |
| `LLM_API_KEY_FILE` | `/run/secrets/llm_api_key` | Arquivo da chave dentro do contêiner. Arquivo ausente ou vazio derruba a subida |
| `LLM_API_KEY_HEADER` | `authorization` | `authorization` manda `Authorization: Bearer <chave>`; `api-key` manda o cabeçalho `api-key`, usado pelo Azure OpenAI com chave |
| `LLM_REASONING_EFFORT` | vazio | Quando tem valor, vai no campo `reasoning_effort`. `none` desliga o raciocínio do qwen3 no Ollama. Nem todo modelo aceita todo valor: deixe vazio se o provedor recusar |

## Provedores que documentam a API compatível

Conferido nas páginas oficiais em 11/12/2026. Essas páginas mudam: confira de novo antes de usar.

| Provedor | `LLM_BASE_URL` | Observações da documentação |
|---|---|---|
| OpenAI | `https://api.openai.com/v1` | A API de origem. `reasoning_effort` aceita `none`, `minimal`, `low`, `medium`, `high`, `xhigh` e `max`, mas alguns modelos recusam `none` com HTTP 400 ([referência](https://developers.openai.com/api/reference/resources/chat), [raciocínio](https://developers.openai.com/api/docs/guides/reasoning)) |
| Azure OpenAI (API v1) | `https://<recurso>.openai.azure.com/openai/v1` | Com chave, o cabeçalho é `api-key`: use `LLM_API_KEY_HEADER=api-key`. Com token do Microsoft Entra ID, é `Authorization: Bearer` ([ciclo de vida das versões da API](https://learn.microsoft.com/azure/ai-foundry/openai/api-version-lifecycle)) |
| Anthropic | `https://api.anthropic.com/v1` | A própria Anthropic diz que a compatibilidade serve principalmente para testar e comparar modelos, e não é uma solução de produção para a maioria dos casos. Ferramentas são suportadas; `reasoning_effort` é ignorado ([compatibilidade com o SDK da OpenAI](https://platform.claude.com/docs/en/api/openai-sdk)) |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | Ferramentas suportadas. `reasoning_effort: none` só desliga o raciocínio em parte dos modelos ([compatibilidade com a OpenAI](https://aistudio.google.com/docs/openai)) |
| vLLM (servidor próprio) | `http://<servidor>:8000/v1` | Implementa a Chat Completions API para modelos de texto com *chat template* ([servidor compatível](https://docs.vllm.ai/en/latest/serving/online_serving/)) |
| Ollama | `http://ollama:11434/v1` | Um subconjunto da API, com `tools` e `reasoning_effort`, e sem `tool_choice` ([compatibilidade com a OpenAI](https://docs.ollama.com/api/openai-compatibility)) |

Só o Ollama foi testado com o laboratório (11/12/2026, Ollama 0.40.2 e `qwen3:1.7b`). Os demais seguem a documentação deles e não foram executados aqui, porque exigem chave e geram custo.

## O que conferir antes de usar um provedor num parecer

- `docker compose run --rm dev pytest -m ollama` adaptado ao provedor (troque a URL e o modelo do teste `test_ollama_v1_speaks_the_openai_api_with_tool_calls`): o modelo precisa devolver chamadas de ferramenta estruturadas.
- Uma linha de base completa, com execuções suficientes para o intervalo de Wilson que o parecer exige ([medição](medicao.md)).
- O registro em `results/` guarda o provedor e a URL, mas não guarda digest: o provedor pode trocar o modelo por trás do mesmo nome. Anote a versão que ele informa e a data.
- Custo: cada execução do bench é um pedido pago, e a Iara pode chamar o modelo até 4 vezes por pedido (`IARA_MAX_AGENT_STEPS`). Defina um limite de gasto no provedor antes de medir.
- Chave: crie uma chave só para o laboratório, com o menor escopo e o menor limite que o provedor oferecer, e revogue-a no fim.
