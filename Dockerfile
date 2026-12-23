# Shanti OS: servidor só com biblioteca padrão; clona o M-Core (somente leitura) ao iniciar.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY shanti_os ./shanti_os
COPY web ./web
ENV PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 \
    MCORE_AUTOCLONE=1 \
    MCORE_REF=main \
    MCORE_PATH=/tmp/m-core \
    SHANTI_DATA=/tmp/shanti-data
CMD ["python3", "-m", "shanti_os.server"]
