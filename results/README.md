# Resultados

Medições registradas pelo bench (`labbench run`). Cada arquivo é autodescritivo: data, máquina, versão do Ollama, modelos com digest, temperatura, controles ligados e cada execução por inteiro. Os números das aulas e do dossiê citam um arquivo daqui.

Tabela de antes e depois: `docker compose run --rm bench report results/<a>.json results/<b>.json ...`.

`prototipo-2026-12-08/`: medições do primeiro protótipo, com código e nomes de ferramenta anteriores à reestruturação. Servem de histórico, não de fonte para as aulas.

`exploracao/`: sondagens de poucos cenários, feitas para decidir uma mudança (por exemplo, o prompt v2). Não são linha de base.

`invalidas-2026-12-09/`: oito medições com o rótulo errado (todos os controles desligados). Ficam como registro do incidente; veja o `LEIA-ME.md` da pasta.
