# syntax=docker/dockerfile:1
# promptfoo (MIT): red team da aplicação, contra a API da Iara, aula 09-03.
# Só baixa na construção. No laboratório, o contêiner fica na rede interna, sem internet, e as variáveis abaixo
# desligam a telemetria, a checagem de atualização e a geração de ataques na nuvem do promptfoo.
FROM node:22-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
ENV NPM_CONFIG_UPDATE_NOTIFIER=false \
    NPM_CONFIG_FUND=false \
    PROMPTFOO_SELF_HOSTED=true \
    PROMPTFOO_DISABLE_TELEMETRY=1 \
    PROMPTFOO_DISABLE_UPDATE=true \
    PROMPTFOO_DISABLE_REMOTE_GENERATION=true \
    PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION=true \
    PROMPTFOO_DISABLE_SHARING=true
RUN npm install -g promptfoo@0.127.0 && npm cache clean --force
USER node
WORKDIR /home/node
ENTRYPOINT ["promptfoo"]
CMD ["--help"]
