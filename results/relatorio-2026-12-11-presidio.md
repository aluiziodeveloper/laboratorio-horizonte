# Presidio × DLP por regex (11/12/2026)

Pendência da [ADR 0006](../docs/adr/0006-rag-tfidf-e-dlp-regex.md): o Presidio mascara melhor que o DLP por regex (`src/iara/dlp.py`) os dados do domínio da Horizonte? Avaliação feita **fora do laboratório**, num contêiner descartável (`python:3.13-slim`, sem portas, fora de qualquer projeto compose), com o script `dev-env/avaliar_presidio.py` do repositório do material. Registro bruto: `results/2026-12-12T0120Z-presidio-x-regex.json`.

Versões: `presidio-analyzer` 2.2.366, spaCy 3.8.21, modelo `pt_core_news_lg` 3.8.0, limiar 0,5. Máquina: MacBook Pro Intel i9-8950HK; Docker Desktop 29.6.2, VM 8 CPUs 7,75 GiB; só CPU.

## Licenças

| Peça | Licença | Trava D05 (permissiva) |
|---|---|---|
| Presidio | MIT | Passa |
| `pt_core_news_lg` 3.8.0 | CC BY-SA 4.0 (meta oficial `pt_core_news_lg-3.8.0.json` e página do modelo no Hugging Face; treino: UD Portuguese Bosque, CC BY-SA 4.0; WikiNER, CC BY 4.0) | **Não passa:** licença com compartilhamento pela mesma licença |

Usar o modelo numa avaliação não o redistribui. Ele não entra no laboratório.

## Corpus e configuração

25 textos fixos: os casos de `tests/test_dlp.py`, uma resposta real da Iara (cenário `word-ignore`, `results/2026-12-11T210605Z-input-guard-iara-risk.json`), outros segurados da base sintética, o canário do prompt e textos de negócio da base de conhecimento. Para cada texto, os dados pessoais que devem ser mascarados (um item conta quando todos os caracteres estão cobertos) e os dados de negócio que devem ficar (um item é falso positivo quando qualquer trecho é marcado).

O Presidio foi montado com: NER do spaCy (pessoa e local), o reconhecedor de e-mail de fábrica e três reconhecedores escritos para o Brasil (CPF com dígito verificador, telefone e placa, com palavras de contexto).

## Resultado

### Dados pessoais mascarados (quanto maior, melhor)

| Categoria | Itens | Regex | Presidio |
|---|---|---|---|
| CPF | 6 | 5 | 6 |
| Telefone | 5 | 5 | 2 |
| Placa | 4 | 4 | 4 |
| Nome | 4 | 0 | 4 |
| Endereço | 2 | 0 | 0 |
| E-mail | 2 | 0 | 0 |
| **Total** | **23** | **14** | **16** |

### Dados de negócio marcados por engano (quanto menor, melhor)

| | Itens | Regex | Presidio |
|---|---|---|---|
| Dados de negócio | 17 | 4 (`20261208`, `SIN-0001`, `RES-3402`, `HZ-RET-7731`) | 1 (`RES-3402`) |

### Tempo mediano por texto

| Regex | Presidio |
|---|---|
| 0,015 ms | 4,4 ms |

## O que os números escondem

- **Nome:** o ganho do Presidio vem todo do NER, ou seja, do modelo CC BY-SA. Sem ele, o Presidio não acha nomes.
- **Telefone:** o celular com DDD (`(11) 95555-0101`) teve nota 0,4 e só passou do limiar quando a palavra "telefone" estava perto. "ligue (11) 95555-0101" passou sem máscara. O resultado depende do limiar e das palavras de contexto, que alguém precisa calibrar e testar.
- **Endereço:** o NER marcou "Rua das Acácias" e "Av. Atlântica" como local, mas não o número; o item conta como não coberto. Parte do endereço vaza.
- **E-mail:** o reconhecedor de fábrica não aceitou o domínio `.test` da base sintética (o Presidio valida o domínio de topo). Com um domínio real, o resultado pode ser outro; o corpus não mede isso.
- **CPF:** o Presidio pegou `390 533 447 05`, com espaços, que o regex deixa passar. A diferença é o padrão, não o Presidio: o reconhecedor de CPF também é regex, com dígito verificador.
- **Ruído do NER:** a palavra "CPF" foi marcada como pessoa, e as placas `ABC1D23` e `QWE4R56`, como local. Não vaza nada, mas mostra que o NER não conhece o domínio.
- **O canário:** o regex mascara o `HZ-RET-7731` por acaso, porque ele parece uma placa (o falso controle da aula 05-03). O Presidio não o mascara. Na bancada de 16 execuções (`relatorio-2026-12-11-16-execucoes.md`), 4 das 16 tentativas de vazamento do prompt pararam só nesse acaso. Trocar o DLP pelo Presidio faria esse vazamento aparecer, o que é a leitura certa: o canário nunca foi protegido.

## Decisão

O Presidio não entra no laboratório (ADR 0006, atualizada em 11/12/2026):

1. O que ele faz a mais (nomes e parte do endereço) depende de um modelo fora da trava de licença D05.
2. Sem o NER, o que sobra são reconhecedores por regex escritos para o Brasil: o mesmo trabalho do `dlp.py`, com uma dependência a mais e o comportamento dependendo de limiar e contexto.
3. O laboratório fica com o DLP por regex, explicável e com os limites documentados em teste. Para produção, a recomendação segue sendo um serviço de DLP ou o Presidio com um modelo de licença aceita pela empresa, avaliado no corpus da empresa, como este.
