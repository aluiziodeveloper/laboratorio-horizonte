# ADR 0006 · RAG por TF-IDF e DLP por regex no laboratório

**Estado:** aceita · 08/12/2026 · revista em 11/12/2026 (Presidio avaliado e não adotado)

## Contexto

O planejamento previa uma base vetorial leve e o Microsoft Presidio. Para o laboratório, o que importa é: (1) um documento envenenado sobe na busca para uma pergunta inocente; (2) dados pessoais brasileiros são mascarados de forma explicável.

## Decisão

- **RAG:** TF-IDF com cosseno, em memória (`retrieval.py`). Determinístico, sem modelo de embeddings para baixar, e mostra o mesmo fenômeno: quem escreve o documento controla o ranking. Coberto por teste.
- **DLP:** regex para CPF, telefone e placa (`dlp.py`). Os limites são documentados em teste: qualquer número de 8 dígitos parece telefone; nome e endereço passam.

## Consequências

- Menos 1 GB de download e menos um serviço.
- **Presidio avaliado em 11/12/2026 e não adotado** (`results/relatorio-2026-12-11-presidio.md`). Num corpus fixo de 25 textos do domínio, o Presidio mascarou 16 de 23 dados pessoais (regex: 14) e marcou 1 de 17 dados de negócio por engano (regex: 4). O ganho vem dos nomes, achados pelo NER do `pt_core_news_lg`, que é CC BY-SA 4.0 e fica fora da regra de licenças permissivas (D05). Sem o NER, sobram reconhecedores por regex escritos para o Brasil, que dependem de limiar e de palavras de contexto: com eles, o Presidio deixou passar 3 de 5 telefones. O DLP por regex fica; os limites seguem documentados em teste.
- Para produção, a recomendação é um serviço de DLP, ou o Presidio com um modelo de licença aceita pela empresa, avaliado no corpus da empresa com o mesmo método.
