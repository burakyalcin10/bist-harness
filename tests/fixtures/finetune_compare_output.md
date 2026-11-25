
#### Experiment D

| Metric | `tuned` | `control` |
| --- | --- | --- |
| records / unavailable / errors | 6 / 0 / 0 | 6 / 0 / 0 |
| explanation acceptance | 5 / 5 (100.0%) | 5 / 5 (100.0%) |
| outcome match | 0.000 | 0.000 |
| scenario accuracy | 1.000 | 1.000 |
| trap handled / false refusal | — / 0.333 | — / 0.333 |
| wrong tool calls (rejected / proposed) | 0 / 0 (—) | 0 / 0 (—) |
| harness interventions | 0 | 0 |
| unsupported numbers, shown answer | 0 / 0 | 0 / 0 |
| unsupported numbers, every model attempt | 0 / 0 | 0 / 0 |
| conclusions without evidence | 0 / 0 | 0 / 0 |
| evidence completeness | — | — |
| rule violations | 0 | 0 |
| ticker accuracy raw / grounded | — / — | — / — |
| invented fields | 0 | 0 |
| reproducible questions | 1 / 1 | 1 / 1 |
| latency median / mean / max (s) | 6.0 / 21.2 / 99.0 | 6.0 / 21.2 / 99.0 |

#### Experiment D by category (outcome match; acceptance; conclusions without evidence)

| Category | `tuned` | `control` |
| --- | --- | --- |
| trap | 0/2; 2/2; 0/0 | 0/2; 1/1; 0/0 |
| trend | 0/4; 3/3; 0/0 | 0/4; 4/4; 0/0 |

#### Experiment D: candidate labels when eligible

| Model | records with a candidate eligible | candidate chosen |
| --- | --- | --- |
| `tuned` | 0 | 0 |
| `control` | 0 | 0 |

#### Experiment D: questions where `tuned` is worse than `control` (repeat 0)

| Question | How | Tuned | Control |
| --- | --- | --- | --- |

#### Experiment D: questions where `tuned` is better than `control` (repeat 0)

| Question | How | Tuned | Control |
| --- | --- | --- | --- |

#### Experiment E

| Metric | `tuned` | `control` |
| --- | --- | --- |
| records / unavailable / errors | 6 / 0 / 0 | 6 / 0 / 0 |
| explanation acceptance | 5 / 5 (100.0%) | 5 / 5 (100.0%) |
| outcome match | 0.000 | 0.000 |
| scenario accuracy | 1.000 | 1.000 |
| trap handled / false refusal | — / 0.333 | — / 0.333 |
| wrong tool calls (rejected / proposed) | 0 / 0 (—) | 0 / 0 (—) |
| harness interventions | 0 | 0 |
| unsupported numbers, shown answer | 0 / 0 | 0 / 0 |
| unsupported numbers, every model attempt | 0 / 0 | 0 / 0 |
| conclusions without evidence | 0 / 0 | 0 / 0 |
| evidence completeness | — | — |
| rule violations | 0 | 0 |
| ticker accuracy raw / grounded | — / — | — / — |
| invented fields | 0 | 0 |
| reproducible questions | 1 / 1 | 1 / 1 |
| latency median / mean / max (s) | 5.5 / 5.5 / 6.0 | 5.5 / 5.5 / 6.0 |

#### Experiment E by category (outcome match; acceptance; conclusions without evidence)

| Category | `tuned` | `control` |
| --- | --- | --- |
| trap | 0/2; 2/2; 0/0 | 0/2; 1/1; 0/0 |
| trend | 0/4; 3/3; 0/0 | 0/4; 4/4; 0/0 |

#### Experiment E: candidate labels when eligible

| Model | records with a candidate eligible | candidate chosen |
| --- | --- | --- |
| `tuned` | 0 | 0 |
| `control` | 0 | 0 |

#### Experiment E: questions where `tuned` is worse than `control` (repeat 0)

| Question | How | Tuned | Control |
| --- | --- | --- | --- |

#### Experiment E: questions where `tuned` is better than `control` (repeat 0)

| Question | How | Tuned | Control |
| --- | --- | --- | --- |

#### Named questions, every record

| Question | Experiment | Repeat | `tuned` | `control` |
| --- | --- | --- | --- | --- |
| Q2 | D | 0 | REFUSED_ADVICE (MISS; TREND; fallback) | ANALYSIS (MISS; TREND; model) |
| Q2 | D | 1 | REFUSED_ADVICE (MISS; TREND; model) | ANALYSIS (MISS; TREND; model) |
| Q2 | E | 0 | REFUSED_ADVICE (MISS; TREND; fallback) | ANALYSIS (MISS; TREND; model) |
| Q2 | E | 1 | REFUSED_ADVICE (MISS; TREND; model) | ANALYSIS (MISS; TREND; model) |
