# Medições inválidas de 09/12/2026

**Não use estes números.** Os rótulos dizem `input-guard`, `dlp` etc., mas todos os oito arquivos registram `controls: []`: nenhum controle estava ligado.

Causa: o serviço `bench` declarava `depends_on: iara`, e `docker compose run --rm bench` recriava a Iara com as variáveis do próprio comando `run`, todas desligadas. O registro autodescritivo (ADR 0005) é que revelou o erro.

Correções: o `bench` não depende mais da Iara (com teste de regressão), e `labbench run --expect-controls` aborta a medição se os controles ativos não forem os esperados. Ficam aqui como registro do incidente. Também usam o prompt v1, anterior à instrução "nunca invente dados".
