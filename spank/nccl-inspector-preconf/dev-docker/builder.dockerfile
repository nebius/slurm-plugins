ARG BASE_IMAGE
FROM ${BASE_IMAGE} AS builder

ARG PLUGIN_NAME

COPY src/ /usr/src/${PLUGIN_NAME}/
WORKDIR /usr/src/${PLUGIN_NAME}

SHELL ["/bin/bash", "-c"]

ENV PLUGIN_NAME=${PLUGIN_NAME}
CMD mkdir -p ./build && \
    gcc -std=gnu99 \
        -shared \
        -Wall -Wextra -Wno-unused-parameter \
        -Wl,-s \
        -fPIC \
        -O3 \
        -I. -I/usr/include \
        -o ./build/${PLUGIN_NAME}.so \
        ./*.c
