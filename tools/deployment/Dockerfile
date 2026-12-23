FROM ubuntu:24.04 AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git cmake make g++ python3 libsqlite3-dev libssl-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /source
COPY CMakeLists.txt ./
COPY src/ src/
COPY tools/cmake/ tools/cmake/
COPY docs/06-licensing/THIRD_PARTY_NOTICES.txt docs/06-licensing/
RUN cmake -S . -B /build -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF -DBUILD_TESTING=OFF \
    && cmake --build /build --parallel 4 \
    && cmake --install /build --prefix /opt/asr \
    && /opt/asr/bin/asr-tool --version

FROM ubuntu:24.04
RUN apt-get -o Acquire::Retries=4 update && apt-get -o Acquire::Retries=4 install -y --no-install-recommends \
    ca-certificates curl ffmpeg libgomp1 libsqlite3-0 libssl3t64 python3 python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir /inbox /data /cache && chown ubuntu:ubuntu /data /cache
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv
COPY --from=builder /opt/asr /opt/asr
ENV PATH="/opt/asr/bin:${PATH}" ASR_TASK_DIRECTORY=/data/tasks XDG_CACHE_HOME=/cache \
    ASR_CONTAINER_BIND=1 NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER ubuntu
RUN mkdir -p /cache/asr-tool && asr-tool models list > /dev/null && asr-tool hardware && asr-tool serve --help > /dev/null
EXPOSE 8765
ENTRYPOINT ["asr-tool"]
CMD ["serve", "--uploads", "/data/uploads"]
