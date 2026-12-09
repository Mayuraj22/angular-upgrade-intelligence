# infra

## Build sandbox (`sandbox/`)

The Docker image that verification jobs run in. Each job gets a **fresh, single-use container** that's deleted afterwards.

There is one image per Node major, because old Angular releases only run on old Node. The runner picks the image from the project's Angular version:

| Project Angular | Image |
|---|---|
| ≤ 14 | `aui-sandbox:node16` |
| 15–16 | `aui-sandbox:node18` |
| 17–18 | `aui-sandbox:node20` |
| 19+ | `aui-sandbox:node22` |

```bash
sh sandbox/build-images.sh        # all four
sh sandbox/build-images.sh 18     # just one
```

The image adds Chromium (for `ng test`) and git to the official Node image. Isolation is applied when a container is started, in [`runners.py`](../python-analysis/aui_analysis/sandbox/runners.py):

- all Linux capabilities dropped except `DAC_OVERRIDE` and `FOWNER` (root must be able to edit files that `docker cp` leaves owned by the host user, which `ng update` does), plus `no-new-privileges`
- 3 GB memory, 2 CPUs, 1024 processes
- `npm ci --ignore-scripts`, so dependency install scripts never run
- the network is disconnected before the project's own code is built or tested (an upgrade run reconnects it only for `ng update`, then cuts it again)
- npm install scripts are switched off for every command

## CI

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every pull request and every push to `main`:

1. **Analysis service tests**: `pytest`, with the TypeScript AST helper installed
2. **Frontend build and tests**: `ng build`, then Karma on headless Chrome
3. **Docker sandbox end-to-end**: builds the Node 18 image, then (a) verifies a real Angular 16 app with a real `npm install` and `ng build`, expecting the `fixed_build` verdict, and (b) runs a real `ng update` from Angular 16 to 17 on it and builds the result
