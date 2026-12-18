# Maestro on RunPod

The `RunPod image` GitHub Actions workflow builds `docker/runpod/Dockerfile` on
every push to `main` and publishes `ghcr.io/<owner>/maestro:latest`.

## Template settings

| Field | Value |
| --- | --- |
| Container image | `ghcr.io/<owner>/maestro:latest` |
| Container disk | 60 GB |
| Volume disk | 150 GB or more (models are large) |
| Volume mount path | `/workspace` |
| Expose HTTP ports | `7860` |
| Environment variables | none required (`HF_TOKEN` optional, for gated Hugging Face models) |

Choose GPUs whose host driver supports **CUDA 13.0** (driver 580+): in RunPod's
pod filters set *CUDA version* to 13.0 or newer. The image uses PyTorch 2.10 /
CUDA 13.0, like Maestro's Pinokio install on RTX 40/50 and Hopper/Blackwell GPUs.

Open Maestro from the pod's **Connect → HTTP 7860** button
(`https://<pod-id>-7860.proxy.runpod.net`). Anyone with that URL can use the
app; Maestro has no login of its own.

## Storage

Code and the Python environment are baked into the image. On start,
`entrypoint.sh` copies the code to `/workspace/maestro` and runs it from there,
so everything Maestro writes next to it (`app/ckpts`, LoRAs, `app/outputs`,
settings, `wgp_config.json`, uploads) stays on the volume, as does the Hugging
Face cache in `/workspace/hf-cache`. Updating the image never deletes that data.

## Private image

GitHub Container Registry packages start private. Either make the `maestro`
package public (GitHub → your profile → Packages → maestro → Package settings →
Change visibility), or add registry credentials to the RunPod template
(username: your GitHub user, password: a token with `read:packages`).

## Local build

```
docker build -f docker/runpod/Dockerfile -t maestro .
docker run --gpus all -p 7860:7860 -v maestro-data:/workspace maestro
```
