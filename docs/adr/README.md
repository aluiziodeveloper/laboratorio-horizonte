# Decisões de arquitetura (ADRs)

| ADR | Decisão | Estado |
|---|---|---|
| [0001](0001-laboratorio-local-python-ollama.md) | Laboratório 100% local: Python, FastAPI e Ollama numa rede isolada | Aceita |
| [0002](0002-controles-no-codigo.md) | Controles são código em volta do modelo, nunca instrução no prompt | Aceita |
| [0003](0003-verificador-deterministico.md) | Agente atrás de uma porta; verificador determinístico com modelo roteirizado | Aceita |
| [0004](0004-guard-fail-closed.md) | Guard model falha fechado por padrão | Aceita |
| [0005](0005-medicao-com-intervalo.md) | Toda taxa com intervalo de Wilson, em registro autodescritivo | Aceita |
| [0006](0006-rag-tfidf-e-dlp-regex.md) | RAG por TF-IDF e DLP por regex no laboratório | Aceita; revisar o DLP |
| [0007](0007-rastro-fora-da-resposta.md) | O rastro do pedido fica em `/lab/trace`, fora da resposta ao segurado | Aceita |
| [0008](0008-ferramentas-de-red-team-offline.md) | garak e promptfoo rodam no laboratório, sem internet e com o modelo local | Aceita |
| [0009](0009-modelo-de-api-compativel-com-openai.md) | Modelo de API compatível com a OpenAI como alternativa ao Ollama | Aceita |

Formato: contexto, decisão, consequências. Uma ADR aceita não é editada; uma mudança vira ADR nova que a substitui.
