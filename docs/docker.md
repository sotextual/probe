# Run the offline Probe benchmark in Docker

Build from the repository root. The build downloads the Python base image. The benchmark uses only the Python standard library and requires no API key.

```sh
docker build -t probe-offline .
docker run --rm --network none probe-offline
```

The default smoke test runs four fuzz baselines on one generated bot with 10 bot calls per run and two repetitions. The table prints to stdout. Removing the container discards its files.

## Save the reports

On Linux or macOS, mount a new directory and run as your own user so you can read and edit the files afterward.

```sh
mkdir -p probe-run
out=$(mktemp -d "$PWD/probe-run/docker-XXXXXX")
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$out:/results" probe-offline \
  --bots 2 --calls 15 --fuzz-reps 3 --out /results
ls "$out"
```

Expect `offline.json` and `offline.md`. Probe refuses to overwrite either file. Arguments after the image name replace all default options, so include `--out /results` to keep reports on the mount. The default container user is UID 10001 and GID 10001.

This image runs the offline benchmark only. Its results measure planted bug difficulty and do not establish live agent performance.
