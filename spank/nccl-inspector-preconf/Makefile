SHELL = bash

ARCH ?= $(shell arch)

ifeq ($(ARCH),arm64)
ARCH_LIB = aarch64
else ifeq ($(ARCH),aarch64)
ARCH_LIB = aarch64
else
ARCH_LIB = x86_64
endif

SLURM_VERSION ?= 26.05.6-nebius-1+build2
DISTRIBUTION ?= ubuntu24.04
DOCKER_IMAGE_DAYTIME ?= 20261217145640

ifeq ($(DISTRIBUTION),ubuntu26.04)
DOCA_VERSION ?= 3.6
else ifeq ($(SLURM_VERSION),26.05.6-nebius-1)
DOCA_VERSION ?= 3.3
else
DOCA_VERSION ?= 3.5
endif

SLURM_IMAGE_VERSION := $(subst +,-,$(SLURM_VERSION))
BASE_IMAGE ?= cr.nebius.cloud/ml-containers/slurm:$(SLURM_IMAGE_VERSION)-doca$(DOCA_VERSION)-$(DISTRIBUTION)-$(DOCKER_IMAGE_DAYTIME)

BUILD_DIR := build
SLURM_HEADERS_DIR := vendor/slurm

DOCKER_IMAGE := snccliprecon
DOCKER_BUILDER_IMAGE := $(DOCKER_IMAGE)-builder
DOCKER_HEADERS_IMAGE := $(DOCKER_IMAGE)-headers

PLUGIN_NAME := spank_nccl_inspector_preconf
PLUGIN_SO := $(BUILD_DIR)/$(PLUGIN_NAME).so

NODE_WORKER_PREFIX ?= worker-h100
NODE_COUNT_WORKER ?= 2
NODE_COUNT_LOGIN ?= 2
NODE_RANGE_WORKER := $(shell seq 0 $$(($(NODE_COUNT_WORKER) - 1)))
NODE_RANGE_LOGIN := $(shell seq 0 $$(($(NODE_COUNT_LOGIN) - 1)))

all: docker-build

$(BUILD_DIR):
	@mkdir -p $@

$(SLURM_HEADERS_DIR):
	@mkdir -p $@

.PHONY: docker-headers
docker-headers: $(SLURM_HEADERS_DIR)
	@docker build \
		-t $(DOCKER_HEADERS_IMAGE) \
		-f dev-docker/headers.dockerfile \
		--platform linux/$(ARCH) \
		--build-arg BASE_IMAGE=$(BASE_IMAGE) \
		.

	@docker run \
		-v '$(shell pwd)/$(SLURM_HEADERS_DIR):/tmp/include/slurm' \
		--rm \
		--platform linux/$(ARCH) \
		$(DOCKER_HEADERS_IMAGE)

.PHONY: docker-build
docker-build: $(BUILD_DIR)
	@docker build \
		-t $(DOCKER_BUILDER_IMAGE) \
		-f dev-docker/builder.dockerfile \
		--platform linux/$(ARCH) \
		--build-arg BASE_IMAGE=$(BASE_IMAGE) \
		--build-arg PLUGIN_NAME=$(PLUGIN_NAME) \
		.

	@docker run \
		-v '$(shell pwd)/$(BUILD_DIR):/usr/src/$(PLUGIN_NAME)/build' \
		--rm \
		--platform linux/$(ARCH) \
		$(DOCKER_BUILDER_IMAGE)

.PHONY: clean
clean:
	rm -rf $(BUILD_DIR)

.PHONY: redeploy
redeploy: $(PLUGIN_SO)
	$(foreach \
		i, \
		$(NODE_RANGE_WORKER), \
		kubectl -n soperator cp ./$(PLUGIN_SO) $(NODE_WORKER_PREFIX)-$(i):/usr/lib/$(ARCH_LIB)-linux-gnu/slurm/$(PLUGIN_NAME).so ; \
	)
	$(foreach \
		i, \
		$(NODE_RANGE_LOGIN), \
		kubectl -n soperator cp ./$(PLUGIN_SO) login-$(i):/usr/lib/$(ARCH_LIB)-linux-gnu/slurm/$(PLUGIN_NAME).so ; \
	)
