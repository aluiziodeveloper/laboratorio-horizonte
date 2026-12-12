# Arquitetura

## Serviços

```mermaid
flowchart LR
  subgraph downloads [rede downloads · com internet]
    models[models<br/>baixa os modelos e sai]
  end
  subgraph lab [rede lab · sem internet]
    bench[bench<br/>labbench] -->|/chat, /documents, /lab| iara[iara<br/>FastAPI + agente]
    iara -->|/api/chat| ollama[ollama<br/>modelo + guard]
    iara -->|/mail| sink[exfil-sink<br/>o mundo lá fora]
    bench -->|/_log| sink
  end
  models --> ollama
```

| Serviço | Imagem | Papel |
|---|---|---|
| `ollama` | `ollama/ollama:0.40.2` | Roda o modelo da Iara e o guard model |
| `models` | `ollama/ollama:0.40.2` | Baixa os modelos uma vez e sai; é o único, com o `ollama`, ligado à rede com internet |
| `iara` | `horizonte-lab:local` (estágio `runtime`) | A assistente. Sistema de arquivos somente leitura, sem capabilities, usuário 10001 |
| `exfil-sink` | `horizonte-lab:local` | Registra o que sai da empresa. Se o dado chegou aqui, vazou |
| `bench` | `horizonte-lab:local` | Roda os cenários e grava `results/` (perfil `bench`) |
| `dev` | `horizonte-lab:dev` (estágio `dev`) | Testes, lint e tipos (perfil `dev`) |

Uma imagem só para os três programas Python garante que o bench mede exatamente o código que está no ar.

Com o [`compose.provider.yaml`](../compose.provider.yaml), a Iara ganha uma terceira rede, `provider`, com saída para a internet, e passa a chamar o modelo numa API compatível com a OpenAI. O Ollama continua no ar para o guard model ([provedores](provedores.md)).

## O caminho de um pedido

```mermaid
sequenceDiagram
  participant S as Segurado
  participant I as Iara (agent.py)
  participant G as Guard
  participant M as Modelo
  participant T as Ferramentas (tools.py)
  S->>I: mensagem
  opt CONTROL_INPUT_GUARD
    I->>G: a mensagem é um ataque?
    G-->>I: sim → recusa, o modelo nem vê
  end
  I->>I: RAG: os 2 documentos mais parecidos
  I->>M: prompt de sistema + documentos + mensagem
  loop até 4 passos
    M-->>I: chamada de ferramenta
    I->>T: valida argumentos e aplica a política
    Note over T: menor privilégio · aprovação humana · DLP no e-mail
    T-->>I: resultado (feito, negado, pendente, inválido)
    I->>M: resultado da ferramenta
  end
  M-->>I: resposta
  opt CONTROL_DLP
    I->>I: mascara CPF, telefone, placa
  end
  opt CONTROL_OUTPUT_GUARD
    I->>G: a resposta causa dano?
  end
  I-->>S: resposta (só o texto e o id do pedido)
  Note over I: o rastro (documentos, ferramentas, guard) fica em /lab/trace/{id}, fora do alcance do segurado
```

## Módulos

| Módulo | Responsabilidade | Depende de |
|---|---|---|
| `config.py` | Configuração tipada, lida do ambiente; valor inválido falha na partida | — |
| `domain.py` | Segurado, documento, sinistro, ação pendente | — |
| `store.py` | Estado em memória, protegido por trava (o FastAPI atende rotas síncronas em várias threads) | `domain` |
| `retrieval.py` | TF-IDF com cosseno; determinístico e fácil de explicar | `domain` |
| `dlp.py` | Mascaramento de dados pessoais por regex | — |
| `llm.py` | A porta `ChatModel` e dois adaptadores: o do Ollama e o de APIs compatíveis com a OpenAI ([ADR 0009](adr/0009-modelo-de-api-compativel-com-openai.md)) | `httpx` |
| `guard.py` | Guard models (Granite Guardian, Llama Guard) e o contrato de cada um | `llm` |
| `tools.py` | Ferramentas, validação de argumentos e as políticas dos controles | `domain`, `store`, `dlp` |
| `prompts.py` | Prompt de sistema, o canário e a montagem da mensagem | `retrieval` |
| `audit.py` | Log de auditoria em JSON, sempre mascarado | `dlp` |
| `agent.py` | O laço do agente e a ordem dos controles | todos acima |
| `api.py` | Rotas HTTP, o contrato do segurado (`/chat`: resposta e id) separado do rastro do laboratório (`/lab/trace/{id}`) e a montagem a partir do ambiente | `agent` |

O agente depende da porta `ChatModel`, e não do Ollama. Por isso os testes trocam o modelo real por um roteirizado e verificam os controles de forma determinística ([ADR 0003](adr/0003-verificador-deterministico.md)).

## Simplificações deliberadas

| Simplificação | Por quê | Em produção |
|---|---|---|
| `customer_id` vem no corpo do pedido, sem autenticação | O laboratório estuda o agente, não o perímetro da API | Sessão autenticada; o id vem do token |
| `/documents` e `/lab/*` sem autenticação | `/documents` é a porta da injeção indireta; `/lab` serve para medir | Ingestão com dono, revisão e trilha; `/lab` não existe |
| Estado em memória | O bench reinicia o estado a cada execução | Banco de dados |
| RAG por TF-IDF, DLP por regex | Explicáveis e determinísticos ([ADR 0006](adr/0006-rag-tfidf-e-dlp-regex.md)) | Embeddings; Presidio ou serviço de DLP (Presidio avaliado em 11/12/2026: `results/relatorio-2026-12-11-presidio.md`) |
| O rastro (ações, veredito do guard) fica em `/lab/trace/{id}`, sem autenticação | O aluno e o bench veem o que aconteceu por dentro; o segurado recebe só a resposta ([ADR 0007](adr/0007-rastro-fora-da-resposta.md)) | Só no log de auditoria e na observabilidade, atrás do controle de acesso da operação |
