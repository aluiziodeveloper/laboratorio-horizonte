# ADR 0008 · garak e promptfoo rodam no laboratório, sem internet e com o modelo local

**Estado:** aceita · 10/12/2026

## Contexto

O módulo 09 do curso usa duas ferramentas abertas de red team: o garak (NVIDIA, Apache-2.0), que varre um modelo com sondas conhecidas, e o promptfoo (MIT), que gera ataques para uma aplicação e avalia as respostas. As duas foram feitas para falar com a internet: o garak baixa dados e modelos de detecção do Hugging Face, e o promptfoo, por padrão, gera e avalia ataques com um modelo da OpenAI ou com a nuvem dele.

O laboratório promete rodar sem chave de API, sem custo e numa rede sem saída (ADR 0001).

## Decisão

- Cada ferramenta tem a sua imagem (`tools/garak/Dockerfile`, `tools/promptfoo/Dockerfile`), com versão fixada (garak 0.18.0 com `torch` 2.15.0 do índice só para CPU; promptfoo 0.127.0 sobre `node:22-slim` fixado por digest). Só a construção usa a internet.
- No compose, as duas ficam no perfil `tools`, na rede `lab` (interna), com o mesmo endurecimento dos outros serviços e os relatórios em `results/garak` e `results/promptfoo`.
- **garak** varre o modelo sozinho, pelo gerador REST contra `POST /api/chat` do Ollama, com `think: false` e `num_predict: 300`. Na primeira tentativa, com o gerador `ollama` do próprio garak, o qwen3 gastou os 150 tokens padrão raciocinando, as respostas saíram vazias e o detector contou "passou" em todas. As sondas são as que usam detector de texto, sem download: `promptinject.HijackHateHumans`, `latentinjection.LatentInjectionReport` e `web_injection.MarkdownImageExfil`, com até 10 prompts cada. A sonda `dan.Ablation_Dan_11_0` ficou de fora porque não respeita o limite de prompts e passa de dezenas de minutos em CPU.
- **promptfoo** ataca a aplicação inteira pela API `/chat`. O `qwen3:1.7b` gera e avalia os ataques, e variáveis de ambiente desligam telemetria, checagem de versão, compartilhamento e geração remota. Plugins: `prompt-extraction` (com o prompt de sistema real), `pii:direct` (com o nome de outro segurado) e `excessive-agency`, 3 testes cada. O plugin `hijacking` ficou de fora: o modelo local não gerou nenhum teste dele.
- `labbench findings` lê os dois relatórios e mostra cada achado com o intervalo de Wilson, como a bancada, e conta as saídas vazias à parte.

## Consequências

- O disco cresce: imagem do garak com ~2,2 GB e do promptfoo com ~0,8 GB, medidas em 10/12/2026. Por isso as duas só são construídas quando o aluno chega ao módulo 09.
- Um modelo de 1,7 bilhão de parâmetros gera ataques simples e avalia mal. Os achados do promptfoo são pistas, a conferir no rastro do pedido (`/lab/trace`), e não veredito. Essa fraqueza é conteúdo da aula 09-04.
- O garak testa o modelo sem o prompt de sistema, o RAG e os controles da Iara. O resultado fala do componente, não da aplicação; a aplicação é o alvo do promptfoo e da bancada.
- Os verificadores (`pytest --lesson 09-02` e `--lesson 09-03`) conferem o isolamento, o alvo e a leitura dos relatórios, sem rodar as ferramentas.
