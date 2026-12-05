# Berry interpreter of Tasmota (lib/libesp32/berry, the same language version as on the panel).
# Build:  docker build -t nspanel-berry -f tests_berry/Dockerfile tests_berry
# Run:    docker run --rm -v "$PWD:/repo" nspanel-berry
FROM python:3.14-slim
ARG TASMOTA=v16.0.0
RUN apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends gcc libc6-dev make git ca-certificates >/dev/null \
    && rm -rf /var/lib/apt/lists/*
RUN git clone -q --depth 1 --filter=blob:none --sparse -b "$TASMOTA" https://github.com/arendst/Tasmota /tasmota \
    && cd /tasmota \
    && git sparse-checkout set lib/libesp32/berry lib/libesp32/re1.5 lib/libesp32/berry_mapping \
       lib/libesp32/berry_int64 lib/libesp32/berry_custom lib/libesp32/berry_tasmota
WORKDIR /tasmota/lib/libesp32/berry
RUN make -j4 >/tmp/build.log 2>&1 || (tail -40 /tmp/build.log; false)
CMD ["./berry", "/repo/tests_berry/run.be"]
