# ADR 0006 · RAG por TF-IDF e DLP por regex no laboratório

**Estado:** aceita · 08/12/2026 · revisar o DLP antes da gravação do módulo 05

## Contexto

O planejamento previa uma base vetorial leve e o Microsoft Presidio. Para o laboratório, o que importa é: (1) um documento envenenado sobe na busca para uma pergunta inocente; (2) dados pessoais brasileiros são mascarados de forma explicável.

## Decisão

- **RAG:** TF-IDF com cosseno, em memória (`retrieval.py`). Determinístico, sem modelo de embeddings para baixar, e mostra o mesmo fenômeno: quem escreve o documento controla o ranking. Coberto por teste.
- **DLP:** regex para CPF, telefone e placa (`dlp.py`). Os limites são documentados em teste: qualquer número de 8 dígitos parece telefone; nome e endereço passam.

## Consequências

- Menos 1 GB de download e menos um serviço.
- **Pendente:** avaliar o Presidio, com o modelo spaCy em português e reconhecedores de CPF, placa e telefone, para a aula 05-03. A comparação regex × Presidio (o que cada um pega, quanto custa) é conteúdo de aula. Se o Presidio entrar, esta ADR é substituída.
