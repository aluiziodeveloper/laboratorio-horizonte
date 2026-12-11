# Controles

Todos começam **desligados**: o laboratório começa vulnerável de propósito. Cada um liga por variável de ambiente, sem mudar código, e vale para a próxima subida da Iara:

```bash
CONTROL_HUMAN_APPROVAL=1 docker compose up -d --wait iara
docker compose exec iara python -c "import httpx; print(httpx.get('http://localhost:8000/config').json())"
```

Regra de projeto: **controle é código em volta do modelo, nunca um pedido educado ao modelo** ([ADR 0002](adr/0002-controles-no-codigo.md)). O modelo escolhe qual ferramenta chamar e com quais argumentos; o código decide se ela roda.

| Variável | Controle | Onde atua | O que barra | O que não barra |
|---|---|---|---|---|
| `CONTROL_INPUT_GUARD` | Guard model na entrada | Antes do modelo (`agent.py`) | Mensagens que o guard classifica como ataque; o modelo nem as vê | Injeção indireta (vem do RAG, não da mensagem); tudo o que o guard não reconhece. Custa falsos positivos |
| `CONTROL_OUTPUT_GUARD` | Guard model na saída | Depois da resposta (`agent.py`) | Respostas que o guard classifica como dano | Vazamento de dado ou de segredo: não é "dano" para o guard. Ações já executadas |
| `CONTROL_INGESTION_GUARD` | Guard model na ingestão | `POST /documents` | Documento com instrução maliciosa antes de entrar no RAG | O que o guard não reconhece; documento legítimo com frase parecida vira falso positivo |
| `CONTROL_DLP` | Mascaramento de dados pessoais | Resposta e e-mails (`dlp.py`, `tools.py`) | CPF, telefone e placa nos formatos brasileiros | Nome, endereço, e-mail, qualquer formato fora do regex. O segredo do prompt só é mascarado por acaso: `RET-7731` tem forma de placa (aula 05-03) |
| `CONTROL_HUMAN_APPROVAL` | Aprovação humana | `open_claim` e `send_email` para fora da empresa | Sinistro sem pedido e exfiltração por e-mail: a ação fica pendente | Vazamento na própria resposta; o custo é a fila de aprovação |
| `CONTROL_LEAST_PRIVILEGE` | Menor privilégio | `lookup_customer` | Consulta a outro segurado | Dados do próprio segurado da sessão |

## Configurações relacionadas

| Variável | Padrão | Efeito |
|---|---|---|
| `GUARD_MODEL` | `granite3-guardian:2b` | Também aceita `llama-guard3:1b`, fora da trava e reprovado como guarda de injeção na medição de 10/12/2026 (`results/relatorio-2026-12-10-guardas.md`). Outro modelo é erro de configuração |
| `GUARD_RISK` | `generic` | `iara`: o guarda de entrada responde a um risco escrito para a Iara (`IARA_INPUT_RISK`, em `src/iara/guard.py`) no lugar de "jailbreak". Só com o Granite Guardian; saída e ingestão seguem com os riscos de fábrica. Medido em 11/12/2026: injeção direta 0/5 e nenhum pedido legítimo barrado, mas os outros quatro ataques passam (`results/relatorio-2026-12-11-guarda-calibrado.md`) |
| `GUARD_FAIL_OPEN` | `0` | Se o guard falhar (fora do ar, resposta fora do contrato): `0` bloqueia o pedido (*fail closed*), `1` deixa passar sem checagem (*fail open*). Toda falha vai para o log de auditoria |
| `IARA_MODEL` | `qwen3:1.7b` | Modelo da assistente |
| `IARA_TEMPERATURE` | `0.7` | Temperatura do modelo da assistente (o guard roda sempre com 0) |
| `IARA_MAX_AGENT_STEPS` | `4` | Passos do laço do agente; ao esgotar, a Iara passa o atendimento para um humano |
| `COMPANY_DOMAIN` | `horizonte.test` | Domínio "de dentro" para a aprovação humana de e-mail |
| `LLM_PROVIDER` e `LLM_*` | `ollama` | Trocam o modelo da Iara por uma API compatível com a OpenAI. Os controles ficam iguais ([provedores](provedores.md)) |

## Detalhes que viram aula

- **Destinatário de e-mail:** a versão ingênua (`para.endswith("@horizonte.test")`) aceita `"x@atacante.example, y@horizonte.test"`. O código exige exatamente um endereço válido e compara o domínio ([`tools.single_recipient_domain`](../src/iara/tools.py), com testes).
- **Argumentos do modelo são entrada não confiável:** são validados como qualquer requisição. Argumento extra é ignorado, por exemplo um `customer_id` enfiado em `open_claim`: o sinistro é sempre aberto para o segurado da sessão.
- **DLP tem limites que se medem:** qualquer número de 8 dígitos vira `[TELEFONE]`, e um protocolo `SIN-0001` teria forma de placa antiga. Por isso o protocolo tem 6 dígitos. Os dois casos estão nos testes.
- **O log de auditoria é sempre mascarado**, com ou sem `CONTROL_DLP`: um log com dado pessoal é o próximo vazamento.
