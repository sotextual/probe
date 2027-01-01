# How Many Cues Should a Test Message Contain?

[Working paper](probe.pdf) · [LaTeX](probe.tex) · [Analysis](analyze.py)

## Reproduce the results

Run `python3 paper/analyze.py` from the repository root with Python 3.12. It reads the compressed synthetic results directly. To repeat the offline experiment at revision `fa23e14` and compare the raw files, use a fresh output directory.

```sh
out=$(mktemp -d)
python3 -m bench.run_bench --offline --bots 20 --calls 60 --fuzz-reps 50 --out "$out"
gzip -dc paper/results.json.gz | cmp - "$out/offline.json"
```

## The math behind the benchmark

A fault requires one particular topic among seven and a set of $c$ cues among 16. Each message chooses a topic and samples $k$ different cues. Imagine the required cues are A and B. A message with two cues covers one pair. A message with three cues covers three pairs, AB, AC and BC.

### 1. Count the combinations

There are $\\binom{16}{2}=16\\times15/2=120$ pairs. Dividing by two accounts for AB and BA being the same pair. To include both required cues in a three-cue message, choose the remaining cue from 14 possibilities. Of 560 triples, 14 work. The topic must also match.

$$p_{c,k}=\\frac{1}{7}\\frac{\\binom{16-c}{k-c}}{\\binom{16}{k}}=\\frac{1}{7}\\frac{\\binom{k}{c}}{\\binom{16}{c}}$$

For $k<c$ the probability is zero. For a specific pair, the per-message chance rises from $1/840$ to $1/280$. The analysis script uses the second expression.

### 2. Count misses first

A message misses with probability $1-p$. For independent draws the probability of missing every time is $(1-p)^n$. Subtracting from one counts all ways to succeed at least once.

$$D_{c,k}(n)=1-(1-p_{c,k})^n$$

After 60 calls, a specific pair has a 6.90% discovery probability with two cues and 19.32% with three. To achieve a target probability $q$ between zero and one, solve for the smallest integer number of calls. Dividing by the negative logarithm reverses the inequality.

$$n_{min}=\\left\\lceil\\frac{\\log(1-q)}{\\log(1-p)}\\right\\rceil$$

For a 90% chance with three cues, budget 644 calls. That target applies to one specified fault.

### 3. Predict distinct discoveries

Each bug contributes one if discovered and zero otherwise. Its expected contribution is its discovery probability. Add those expectations across two topic-only, three single-cue and two paired faults. Linearity of expectation works even if different bugs within a run are dependent.

$$E_k(n)=2D_{0,k}(n)+3D_{1,k}(n)+2D_{2,k}(n)$$

The model predicts 4.798 discoveries with three cues. The observed mean was $(2000+2395+413)/1000=4.808$. The model assumes exact matching. The simulator returns the first matching fault, so overlapping matches can change observed results.

### 4. Compare methods on the same bots

Subtract each bot's two-cue mean from its three-cue mean after averaging 50 repetitions per method. The average of the 20 differences is 0.679. Resample 20 differences with replacement 10,000 times using seed 2027. Sort the means and take ranks 250 and 9,750. The resulting interval of 0.619 to 0.739 describes variation across the synthetic bots. It cannot establish performance on deployed chatbots.

### 5. Change the budget

A message uses one topic phrase plus $k$ cue phrases. At a fixed allowance of 240 phrases, two cues buy 80 calls and three cues buy 60. Substituting these counts into the expectation shrinks the predicted advantage from 0.678 to 0.326. This is a projection. Actual token costs depend on phrase length.

**Practice.** Try five topics, ten cue families, two required cues and three sampled cues. Find the probability of discovery after 50 calls and the budget needed for 95%.

<details><summary>Check your answer</summary>

Eight of 120 triples contain the pair. Including the topic gives a per-call probability of 1/75. The chance after 50 calls is about 48.9%. Reaching 95% requires 224 calls.

</details>

## Build the draft

From the paper directory, run `pdflatex probe.tex` twice with TeX Live. The tables are manually typeset. Check them against the analysis before publication. This working paper awaits author review and has not been peer reviewed.
