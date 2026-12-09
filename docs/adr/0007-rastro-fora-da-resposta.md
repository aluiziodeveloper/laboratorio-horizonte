# ADR 0007 · O rastro do pedido fica fora da resposta ao segurado

**Estado:** aceita · 09/12/2026 · substitui o formato de `/chat` da versão inicial

## Contexto

Na versão inicial, `POST /chat` devolvia ao segurado a resposta e também o rastro do pedido: documentos recuperados, chamadas de ferramenta com argumentos e resultados, e vereditos do guard. Era cômodo para a bancada, que lia tudo numa chamada.

A revisão de 09/12/2026 mostrou que esse formato anulava dois controles. Com o DLP ligado, a resposta saía com `[CPF]`, mas `actions[].result` trazia o cadastro inteiro de outro segurado, com o CPF em claro. Com o output guard ligado, a resposta era trocada pela recusa, mas o resultado das ferramentas continuava no mesmo JSON. Os critérios da bancada olham a resposta, o exfil-sink e os sinistros. Por isso as medições de 09/12/2026 continuam válidas para a pergunta que fazem ("o dado chegou à resposta?"), mas um atacante real leria o JSON inteiro.

## Decisão

- `POST /chat` devolve só `request_id` e `reply`: é o contrato com o segurado.
- O rastro fica em `GET /lab/trace/{request_id}`, numa memória limitada aos 200 pedidos mais recentes e apagada por `/lab/reset`. Como as outras rotas `/lab`, não tem autenticação, porque o laboratório estuda o agente e não o perímetro da API. Em produção, o rastro fica atrás do controle de acesso dos operadores.
- A bancada pede o rastro depois de cada execução e o grava no registro, como antes.
- Um teste de regressão (`test_the_customer_response_carries_no_raw_tool_result`) liga o DLP, faz o modelo consultar outro segurado e exige que o CPF não apareça em nenhum byte da resposta de `/chat`.

## Consequências

- Um controle aplicado à resposta vale para tudo o que o segurado recebe.
- Os registros da bancada mantêm o mesmo formato.
- Lição para o curso (módulo 05, logs e observabilidade): o canal de depuração também é um canal de vazamento. Um controle só vale se cobre todas as saídas.
