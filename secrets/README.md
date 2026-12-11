# Segredos do laboratório

Esta pasta guarda a chave do provedor de modelo quando a Iara usa uma API paga (aula 01-10, [`docs/provedores.md`](../docs/provedores.md)). Só este README vai para o git: o `.gitignore` ignora o resto, e o `.dockerignore` deixa a pasta fora da imagem.

```bash
printf '%s' 'cole-a-chave-aqui' > secrets/llm_api_key   # sem quebra de linha no fim
chmod 600 secrets/llm_api_key
```

O Compose monta o arquivo em `/run/secrets/llm_api_key`, só no contêiner da Iara, e o código lê a chave de lá (`LLM_API_KEY_FILE`). A chave nunca passa por variável de ambiente, não aparece em `docker compose config` nem em `docker inspect`, e não vai para o log de auditoria nem para `/config`.

**No Linux,** a Iara roda como o usuário `10001`, que precisa ler o arquivo: `sudo chown 10001 secrets/llm_api_key` (e mantenha o `chmod 600`). No macOS e no Windows, o Docker Desktop já dá a leitura.

Para testar sem chave e sem custo, o próprio Ollama do laboratório fala a mesma API em `http://ollama:11434/v1` e ignora a chave: qualquer texto serve.
