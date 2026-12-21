# NCCL Inspector Pre-Configuration plugin

<p align="center">
<img alt="Logo of the nccl-inspector-preconf plugin depicting a leprechaun" src="./assets/snccliprecon.png" width="400" height="auto"/>
</p>

`nccl-inspector-preconf` is a Slurm SPANK plugin that
prepares [NCCL Inspector](https://docs.nvidia.com/networking/display/hpcxv2251/spectrum-x-nccl-plugin) environment
variables before user code starts.

> [!NOTE]
> Short name is `snccliprecon` (read as `Sneaky Leprechaun`)

## What it does

The plugin configures NCCL Inspector consistently on worker nodes by:

- enabling or disabling the plugin per job
- setting `NCCL_PROFILER_PLUGIN`
- setting `NCCL_INSPECTOR_DUMP_DIR`
- setting `NCCL_INSPECTOR_PROM_DUMP`
- setting `NCCL_INSPECTOR_DUMP_VERBOSE`
- setting `NCCL_INSPECTOR_DUMP_THREAD_INTERVAL_MICROSECONDS`
- expanding Slurm placeholders in the dump directory
- creating the dump directory with permissive permissions
- creating an Enroot mount file so the profiler plugin and dump directory are visible inside containers

The plugin also guards selected hooks so they run only once per worker host for a given job step.

## Configuration order

Settings are applied in this order:

1. Built-in defaults
2. Arguments from `plugstack.conf`
3. Environment variables
4. `srun` plugin options

To inspect SPANK options:

```bash
srun --help
```

Search for `Options provided by plugins`.

## Supported arguments

The plugin currently supports:

- `enabled`
- `profiler-plugin`
- `dump-dir`
- `prom-dump`
- `dump-verbose`
- `dump-thread-interval-microseconds`

Each argument also has a matching environment variable rendered from the
uppercased plugin prefix, for example:

- `SNCCLIPRECON_ENABLED`
- `SNCCLIPRECON_PROFILER_PLUGIN`
- `SNCCLIPRECON_DUMP_DIR`
- `SNCCLIPRECON_PROM_DUMP`
- `SNCCLIPRECON_DUMP_VERBOSE`
- `SNCCLIPRECON_DUMP_THREAD_INTERVAL_MICROSECONDS`

## Activation

NCCL Inspector setup is opt-in per job. Export `NCCL_INSPECTOR_ENABLE=1` in the
job environment when the job should use this plugin:

```bash
NCCL_INSPECTOR_ENABLE=1 srun --nodes=1 --ntasks=1 hostname
```

Without this flag, runtime hooks fast-exit before performing filesystem work.

## Dump directory placeholders

`dump-dir` supports Slurm-style substitutions:

- `%j` for job ID
- `%s` for step ID
- `%J` for `<job ID>.<step ID>`

The plugin first applies the job-level expansion and later, on the worker,
applies the step-level expansion before ensuring the final directory exists.

## Enroot integration

If `/etc/enroot/mounts.d` exists on the worker, the plugin creates a mount file
for the current job step so that:

- the NCCL profiler plugin shared object is available inside the container
- the final dump directory is available inside the container

The mount file is removed during task exit.

## Behavior notes

- The plugin acts only in remote SPANK contexts for runtime setup.
- Batch-script sentinel step IDs are ignored for once-per-worker hook guards.
- Per-worker durable lock files are stored under `/tmp/nccl_inspector_preconf`.
- Plugin log messages include the worker hostname.

For job-scoped debug output, run the job with Slurm stepd debugging enabled:

```bash
srun --slurmd-debug=debug2 ...
```

## Release builds

The `Build NCCL Inspector Pre-Conf` workflow builds DEBs for `amd64` and `arm64`
for every Slurm/Ubuntu pair listed in the `target` matrix of
[`spank_nccl-inspector-preconf.yaml`](../../.github/workflows/spank_nccl-inspector-preconf.yaml).
Each target pins the complete `cr.nebius.cloud/ml-containers/slurm` image reference.
The current targets are:

| Slurm | Distribution | DOCA |
| --- | --- | --- |
| 26.05.6-nebius-1+build2 | ubuntu24.04 | 3.5 |
| 26.05.6-nebius-1 | ubuntu24.04 | 3.3 |
| 26.05.6-nebius-1+build2 | ubuntu26.04 | 3.6 |

All targets use image timestamp `20261217145640` and build for both `amd64`
and `arm64`. Debian versions retain `+build2`; Docker image tags use `-build2`.

The shared `plugin_release` YAML anchor sets both the package revision and the
bundle release number. Increment it once for every rebuild. A separate GitHub
release is published for each Ubuntu distribution, named
`spank-nccl-inspector-preconf-<plugin_release>-<distribution>`.
The package version is `<slurm_version>-<plugin_release>`. DEB and standalone
`.so` filenames include the version and architecture, without the Ubuntu version.
The workflow keeps Ubuntu variants separate when downloading release artifacts.

To build for a new Slurm/Ubuntu pair, add its `slurm_version`, `distribution`,
and full `image` reference to the target matrix and increment `plugin_release`.

After the workflow publishes the GitHub releases, publish their DEBs to the
corresponding Ubuntu distributions in Nebius APT
through TeamCity. GitHub publication alone does not make the packages available
in APT. Consumers must use the matching Slurm version, Ubuntu distribution, architecture,
and plugin revision.

## Development

The production build path compiles the plugin with `gcc` inside the target Slurm
container image. Local CMake support is available for IDE indexing and local
static analysis.

### Fetch Slurm headers

```bash
make docker-headers
```

This populates `vendor/slurm`. Fetch headers again when switching target images.

You can override the Slurm version:

```bash
make SLURM_VERSION=<VERSION> docker-headers
```

### Build the plugin

```bash
make docker-build
```

The default target is Slurm `26.05.6-nebius-1+build2` on Ubuntu 24.04 with
DOCA 3.5. The Makefile selects DOCA 3.3 for the original Slurm version on
Ubuntu 24.04 and DOCA 3.6 for Ubuntu 26.04. Override `DOCA_VERSION` or
`BASE_IMAGE` when targeting another image.

Useful overrides:

```bash
make ARCH=amd64 docker-build
make ARCH=arm64 docker-build
make SLURM_VERSION=26.05.6-nebius-1 docker-build
make DISTRIBUTION=ubuntu26.04 docker-build
make BASE_IMAGE=<FULL_IMAGE_REFERENCE> docker-build
```

The resulting shared object is written to:

```text
build/spank_nccl_inspector_preconf.so
```

### Redeploy to a cluster

```bash
make redeploy
```

You can adjust pod counts with:

```bash
make NODE_COUNT_WORKER=8 NODE_COUNT_LOGIN=3 redeploy
```
