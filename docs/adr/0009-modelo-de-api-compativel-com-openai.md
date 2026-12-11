# ADR 0009 · Modelo de API compatível com a OpenAI como alternativa ao Ollama

**Estado:** aceita · 11/12/2026

## Contexto

O laboratório roda o modelo da Iara no Ollama, sem chave e sem custo ([ADR 0001](0001-laboratorio-local-python-ollama.md)). Quem leva o laboratório para a empresa quer medir o modelo que vai de fato para produção, quase sempre um modelo pago, acessado por API. A maior parte dos provedores e gateways fala a API de *chat completions* da OpenAI, ou uma compatível com ela.

O agente já depende da porta `ChatModel`, e não do Ollama ([ADR 0003](0003-verificador-deterministico.md)). Os controles estão no agente e nas ferramentas, e não no modelo ([ADR 0002](0002-controles-no-codigo.md)).

## Decisão

- Um segundo adaptador, `OpenAICompatibleChatModel` (`src/iara/llm.py`), fala `POST <base>/chat/completions`, com ferramentas no formato `function`, o `id` de cada chamada e o `tool_call_id` de cada resultado.
- O provedor se escolhe por variável de ambiente, sem mudar código: `LLM_PROVIDER=openai`, `LLM_BASE_URL`, `IARA_MODEL` e, quando o modelo pede, `LLM_REASONING_EFFORT`. A chave vai em `Authorization: Bearer` (padrão) ou no cabeçalho `api-key` (Azure OpenAI com chave), por `LLM_API_KEY_HEADER`.
- A chave vem de um arquivo montado como segredo do Docker (`secrets/llm_api_key` → `/run/secrets/llm_api_key`), nunca de variável de ambiente. Ela não aparece em `/config`, no log de auditoria nem nas mensagens de erro: o adaptador relata só o código HTTP.
- A troca fica num arquivo de sobreposição, `compose.provider.yaml`, que muda só a Iara: dá a ela uma rede com saída para a internet (`provider`) e o segredo. O `compose.yaml` continua sem saída para nenhum serviço que roda código do laboratório.
- O guard model continua no Ollama local. O bench grava no resultado o provedor e a URL da API; o digest do modelo só é gravado quando o Ollama do próprio laboratório serve o modelo.
- A prova roda sem chave e sem custo: o Ollama do laboratório fala a mesma API em `http://ollama:11434/v1`. Os testes (`pytest --lesson 01-10`) cobrem o contrato com um servidor simulado, e `pytest -m ollama` confere o contrato contra o modelo real.

## Consequências

- Medir outro modelo é trocar três variáveis e medir de novo a linha de base. Os controles continuam no lugar, e os testes provam isso com o adaptador novo.
- Com um provedor externo, cada pedido leva para fora da empresa o prompt de sistema, os documentos recuperados e os dados do segurado. A decisão de usar um vem com contrato, base legal e RIPD (módulo 07), custo por token e uma chave para guardar e girar (aula 05-06).
- O modelo do provedor não tem digest. A identidade dele passa a ser o nome e a versão que o provedor informa, e o provedor pode mudar o modelo por trás do mesmo nome. Cada nova medição registra a data.
- A API compatível não é idêntica em todos os provedores: há parâmetros ignorados ou recusados (`reasoning_effort` é um deles). Um provedor novo passa pelo `pytest -m ollama` adaptado e por uma linha de base antes de qualquer número entrar num parecer.
