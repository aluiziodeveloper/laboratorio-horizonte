# syntax=docker/dockerfile:1
# garak (NVIDIA, Apache-2.0): varredura de vulnerabilidades de LLM, aula 09-02.
# O torch vem do índice "cpu" do PyTorch: a roda padrão do PyPI traz bibliotecas CUDA e passa de alguns GB.
# A imagem só baixa na construção; no laboratório, o contêiner fica na rede interna, sem internet.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends libmagic1 && rm -rf /var/lib/apt/lists/*
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
 && pip install garak==0.18.0
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin lab
USER lab
WORKDIR /home/lab
ENTRYPOINT ["python", "-m", "garak"]
CMD ["--help"]
