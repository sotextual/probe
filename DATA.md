# Dataset and recorded evidence

## Provenance

Existing benchmark corpus and reports described in the README. The source corpus assigns each message to tune or check; the simulation and offline report are separate recorded artifacts.

Source commit: `6d2a3125b6e8cae06a58eebb948808d21b011393`. The [manifest](data-manifest.json) records exact bytes, SHA-256 digests, and record counts. The source commit identifies where the files came from; it is not a claim that the original data collection is reproducible.

| File | Role | Records |
| --- | --- | ---: |
| `bench/data/plain_messages.json` | Plain-message corpus with tune/check membership | 170 |
| `bench/results/simulate.json` | Recorded simulation results | 5 |
| `bench/results/offline.md` | Recorded offline report | — |

## Verify locally

No network, API key, or model calls are required (Python 3.12).

```sh
python tools/verify_snapshot.py
python tools/check_dataset.py
python -m unittest discover -s tools -p 'test_verify_snapshot.py' -v
```

The integrity workflow executes these commands on pushes and pull requests. The tune and check sets must both be nonempty and have no case-folded, trimmed duplicate messages within or across the sets.

## Interpretation

The 85 tune and 85 check messages have no exact normalized overlap. This check does not detect semantic near-duplicates or establish that the check split has never been used for tuning. No new live model evaluation was run.

## Changes to evidence

Treat this snapshot as a versioned baseline. Do not overwrite recorded results to improve a metric. For a new collection or evaluation, record the upstream version, collection rules, split policy, configuration, seed where applicable, and metric definition. Use a new versioned location, add a separate manifest, and document the comparison and its limitations. Review any data or manifest changes together; a digest verifies identity, not accuracy or licensing.
