# ADR 0001 · Laboratório 100% local: Python, FastAPI e Ollama numa rede isolada

**Estado:** aceita · 08/12/2026

## Contexto

O público do curso é corporativo: empresas não liberam dados reais nem cartão de crédito para testes, e o aluno nem sempre tem permissão para instalar ferramentas na máquina. O planejamento do curso fixa: sem chave de API, dados sintéticos e rede isolada (D04), licenças permissivas (D05) e alvo de 8 GB de RAM, só CPU.

## Decisão

- **Ollama** num contêiner (`ollama/ollama:0.40.2`, a mesma versão do curso de Go do autor) serve o modelo da assistente e o guard model.
- **Python 3.13 + FastAPI** para a Iara: legível por quem não programa no dia a dia e com tipagem estrita disponível.
- **Docker Compose** com duas redes: `lab` (`internal: true`, sem rota para fora) e `downloads`, usada só pelo `ollama` e pelo `models`.
- Uma imagem para os três programas Python (Iara, exfil-sink, bench).

## Consequências

- O primeiro `up` baixa ~7 GB. A imagem do Ollama (amd64) tem 3,78 GB comprimidos, porque traz bibliotecas de GPU. Em 08/12/2026, numa conexão de ~1 MB/s, levou mais de 3 horas e caiu uma vez por falha de DNS. A aula 01-04 precisa avisar.
- Tudo roda sem chave e sem custo, dentro de qualquer política de TI que permita Docker.
