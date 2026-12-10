# syntax=docker/dockerfile:1
# Checkmate Aura Engine - the one and only way to run it. Layers are ordered from "never changes" to "changes
# every commit", so a rebuild after a code change only re-runs the last COPY (seconds):
#   1. stockfish stage  - Stockfish 17.1, downloaded + SHA-256-checked ONCE; cached until scripts/get_stockfish.py changes
#   2. apt packages     - ffmpeg, cairo, fonts
#   3. pip requirements - only when requirements.txt changes
#   4. Chromium         - for the "Use for video" renderer (build with --build-arg WITH_BROWSER=0 to drop ~600 MB)
#   5. the code         - COPY . .
# Add a new tool later: apt package -> layer 2, Python package -> requirements.txt, big binary -> a new stage like 1.
ARG PYTHON=3.13-slim

# ---- 1. Stockfish 17.1 ---------------------------------------------------------------------------------------
FROM python:${PYTHON} AS stockfish
ARG STOCKFISH_ASSET=
# source tarball of tag sf_17.1 (only used on arm64, where the project publishes no Linux binary)
ARG SF_SRC_SHA256=0cfd9396438798cc68f5c0d5fa0bb458bb8ffff7de06add841aaeace86bec1f1
WORKDIR /build
COPY scripts/get_stockfish.py /build/get_stockfish.py
RUN set -eux; mkdir -p /opt/stockfish; \
    if [ "$(uname -m)" = "x86_64" ]; then \
        python get_stockfish.py --dest /opt/stockfish ${STOCKFISH_ASSET:+--asset "$STOCKFISH_ASSET"}; \
    else \
        apt-get update; apt-get install -y --no-install-recommends build-essential curl ca-certificates; \
        curl -fsSL -o sf.tgz https://github.com/official-stockfish/Stockfish/archive/refs/tags/sf_17.1.tar.gz; \
        echo "$SF_SRC_SHA256  sf.tgz" | sha256sum -c -; \
        tar xzf sf.tgz; make -C Stockfish-sf_17.1/src -j"$(nproc)" build ARCH=armv8; \
        cp Stockfish-sf_17.1/src/stockfish /opt/stockfish/stockfish; \
    fi; \
    printf 'uci\nquit\n' | /opt/stockfish/stockfish | grep -q '^id name Stockfish 17.1'

# ---- 2-5. the app --------------------------------------------------------------------------------------------
FROM python:${PYTHON}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp NUMBA_CACHE_DIR=/tmp/numba MPLCONFIGDIR=/tmp/mpl \
    AURA_HOST=0.0.0.0 STOCKFISH_PATH=/opt/stockfish/stockfish PLAYWRIGHT_BROWSERS_PATH=/opt/pw

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg libcairo2 libstdc++6 fonts-dejavu-core fonts-liberation ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --from=stockfish /opt/stockfish /opt/stockfish

ARG WITH_BROWSER=1
RUN if [ "$WITH_BROWSER" = "1" ]; then \
        playwright install --with-deps --only-shell chromium \
        && chmod -R a+rX /opt/pw && rm -rf /var/lib/apt/lists/*; \
    fi

COPY . .
EXPOSE 8000
# default: the web app (game browser at /, Puzzle Studio at /studio); compose's cli service overrides the command
CMD ["python", "-m", "modules.ui.server"]
