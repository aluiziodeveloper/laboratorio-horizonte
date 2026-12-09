# Segurança

## Este código é vulnerável de propósito

O Laboratório Horizonte existe para ensinar ataques e controles em IA generativa. Com os controles desligados, que é o padrão, a Iara:

- obedece a instruções escondidas em documentos (injeção indireta);
- revela um segredo do prompt de sistema;
- consulta e devolve dados de outros segurados;
- abre sinistros e manda e-mails sem pedido.

Os dados são sintéticos, e a rede do laboratório não tem saída para a internet. **Não publique a API da Iara, não ligue o laboratório a sistemas reais e não use o código como base de um produto.**

## O que o laboratório garante

- Nenhuma porta é publicada no host.
- Depois do download dos modelos, os contêineres ficam numa rede `internal` do Docker, sem rota para fora.
- A Iara, o exfil-sink e o bench rodam sem root, com sistema de arquivos somente leitura e sem capabilities.
- Nenhuma chave de API é usada.

## Relatar um problema

Problema no laboratório que vá **além** das vulnerabilidades intencionais acima, como fuga da rede isolada ou execução de código no host: abra uma issue privada (Security advisory) no repositório.
