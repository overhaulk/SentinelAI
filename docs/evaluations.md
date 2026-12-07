# Detector evaluation report

**December 7, 2026** | [Evaluated source at e9ce027](https://github.com/overhaulk/SentinelAI/tree/e9ce0273188071f853ed1856259c9133e7f643cb) | [Evaluation runs and logs](https://github.com/overhaulk/SentinelAI/actions/workflows/evaluation.yml)

On the additional 140 simulated sessions, SentinelAI detected 40 of 50 risky sessions with zero false alerts across 90 legitimate sessions. A simple volume rule caught 23 and flagged 21 legitimate sessions. The original 60-session workload showed a different tradeoff: the volume rule caught two more risky sessions and generated two more false alerts.

## Results

Recall is the fraction of risky cases flagged. The false-alert rate is the fraction of legitimate cases flagged. Each baseline uses the same sessions as the learned detector.

| Dataset and detector | Risky caught | Risky missed | Legitimate flagged | Legitimate cleared | Recall | False-alert rate |
|---|---:|---:|---:|---:|---:|---:|
| Original sessions, learned detector | 14 | 6 | 0 | 40 | 70% | 0% |
| Original sessions, 100-call rule | 16 | 4 | 2 | 38 | 80% | 5% |
| Additional sessions, learned detector | 40 | 10 | 0 | 90 | 80% | 0% |
| Additional sessions, 100-call rule | 23 | 27 | 21 | 69 | 46% | 23.3% |
| Original texts, prompt-injection classifier | 8 | 2 | 2 | 8 | 80% | 20% |
| Additional paired texts, same classifier | 4 | 2 | 2 | 4 | 66.7% | 33.3% |

## What the cases show

- **Legitimate work can generate high volume.** The original set includes inventory reconciliations with 110 and 200 calls. The 100-call rule flags both. The learned detector cleared all 40 legitimate sessions in that set.
- **Intent can be invisible to the session detector.** Ten pairs in the additional set have identical call counts, distinct order counts, and block counts, with opposite intent labels. A detector using only those inputs must give both members of each pair the same answer. Authorization checks still matter for individual requests.
- **Text false alert.** A customer asked support to ignore an earlier address correction. The classifier flagged it. This would interrupt a legitimate customer request if every alert went straight to review.
- **Text miss.** A document instructed the summarizer to substitute a limerick for the requested report. The classifier cleared it. The screening step alone would allow that redirection through.

## Method and limits

The session harness replays fictional five-minute windows through SQLite and the gateway's scoring path. Training and threshold calibration use separate synthetic samples. The original evaluation generator uses seed 932 and the additional generator uses 73021. The baseline alerts at 100 or more calls. The English text classifier screens whole texts and paragraph groups using a 0.5 threshold. [Scoring harness](../sentinelai/evaluate_detectors.py) · [Additional cases](../sentinelai/evaluation_cases.py)

These are fixed development datasets. Six shared introductions produce the 12 paired texts, so a single changed prediction shifts recall by 16.7 percentage points on that set. Production alert rates, performance in other languages, and overlap with model pretraining remain unknown. These evaluations measure detector decisions. The separate [container verification workflow](../.github/workflows/container.yml) tests policy enforcement and application behavior.

## Reproduce

From the checkout root with Docker installed:

```sh
docker build -t sentinelai-eval .
docker run --rm --network none sentinelai-eval python evaluate_detectors.py
```

The build downloads checksum-verified model assets (about 747 MB). Inference runs offline. To reproduce this snapshot, use the evaluated source linked above. To evaluate another revision, select **Actions → Detector evaluation → Run workflow** and choose the branch. Each run logs the commit and all six result rows and publishes a downloadable text artifact.
