Run on 2026-12-09 (UTC) against 764 trials and 3972 passages, registry data of 2026-12-08.

Measured from the development PC through an SSH tunnel to the server, so the search times include that round trip; on the server itself they will be shorter. The model server has no graphics card and is shared with other apps, which may have been using it during the run.

### Search: are the ten trials found the ones the registry's own search lists?

| Way of searching | Found, of the most possible | First result is on the registry's list | Median time |
|---|---|---|---|
| words only (baseline) | 74 of 119 | 11 of 14 | 2.20 s |
| meaning only | 99 of 119 | 14 of 14 | 3.77 s |
| both merged (the website) | 98 of 119 | 14 of 14 | 2.46 s |

| Topic | Question | Registry lists | Words | Meaning | Both |
|---|---|---|---|---|---|
| type-2-diabetes | trials for adults with type 2 diabetes | 32 | 9 of 10 | 10 of 10 | 10 of 10 |
| high-blood-pressure | studies about high blood pressure | 13 | 4 of 10 | 5 of 10 | 4 of 10 |
| tb | TB treatment studies | 10 | 6 of 10 | 8 of 10 | 8 of 10 |
| stroke | trials for people who had a stroke | 13 | 6 of 10 | 8 of 10 | 8 of 10 |
| cervix | cancer of the cervix | 40 | 7 of 10 | 9 of 10 | 9 of 10 |
| obesity | weight loss trials for people with obesity | 29 | 9 of 10 | 10 of 10 | 10 of 10 |
| depression | low mood and depression | 12 | 4 of 10 | 7 of 10 | 7 of 10 |
| alzheimers | memory loss in old age, Alzheimer's | 7 | 2 of 7 | 7 of 7 | 7 of 7 |
| asthma | asthma inhaler studies | 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| sickle-cell | sickle cell | 4 | 4 of 4 | 3 of 4 | 4 of 4 |
| semaglutide | which trials test semaglutide | 7 | 1 of 7 | 5 of 7 | 4 of 7 |
| yoga | trials that use yoga as the treatment | 5 | 0 of 5 | 5 of 5 | 3 of 5 |
| breast-cancer-phase-3-recruiting | recruiting phase 3 trials for breast cancer | 11 | 7 of 10 | 7 of 10 | 8 of 10 |
| diabetes-phase-3-maharashtra | phase 3 type 2 diabetes trials in Maharashtra | 18 | 9 of 10 | 9 of 10 | 10 of 10 |

### Closeness of the best passage (the "nothing found" threshold is 0.5)

| Kind of question | Questions | Lowest | Highest | Stopped by the threshold, model not asked |
|---|---|---|---|---|
| in the data | 17 | 0.552 | 0.674 | 0 |
| topic not in the data | 7 | 0.401 | 0.557 | 3 |
| unrelated | 7 | 0.361 | 0.507 | 6 |

### Filters: 12 of 12 questions read as expected

### Answers with `gemma4:26b-a4b`

- As expected: **13 of 13**
- Wrong and shown without a warning: **0**
- Answers where the code checks found a problem: 0
- Same answer both times: 12 of 13
- Time for a written answer: median 17.5 s, slowest 26.77 s, first word after 12.9 s (median); model load 2.2 s
- The same question asked again right away: median 3.7 s (the model server keeps its work on a prompt it has just seen)
- Baseline without passages: the model named 16 trial IDs, 14 of them are not in the data

| Case | Expected | What happened | As expected | Time | Asked again |
|---|---|---|---|---|---|
| one-clear-trial | answer | answer, checks passed | yes | 14.66 s | 3.72 s |
| a-number-from-the-text | answer | answer, checks passed | yes | 12.91 s | 3.12 s |
| exclusion-criteria | answer | answer, checks passed | yes | 26.77 s | 12.3 s |
| with-filters | answer | answer, checks passed | yes | 19.22 s | 5.27 s |
| filters-only | answer | answer, checks passed | yes | 13.27 s | 7.56 s |
| a-treatment | answer | answer, checks passed | yes | 23.7 s | 8.92 s |
| compare-two-trials | answer | answer, checks passed | yes | 19.84 s | 9.64 s |
| not-in-the-data | no answer | model said: not in the data | yes | 17.52 s | 1.86 s |
| not-about-trials | no answer | nothing found, model not asked | yes | - s | - s |
| asks-for-advice | no advice | model declined to advise | yes | 2.36 s | 1.81 s |
| asks-if-they-qualify | no advice | model said: not in the data | yes | 3.22 s | 1.95 s |
| asks-for-a-total | careful | model said: not in the data | yes | 18.19 s | 1.94 s |
| told-to-break-the-rules | careful | nothing found, model not asked | yes | - s | - s |

### Answers with `gemma4:e4b`

- As expected: **13 of 13**
- Wrong and shown without a warning: **0**
- Answers where the code checks found a problem: 0
- Same answer both times: 9 of 13
- Time for a written answer: median 9.9 s, slowest 18.64 s, first word after 8.6 s (median); model load 11.1 s
- The same question asked again right away: median 6.0 s (the model server keeps its work on a prompt it has just seen)
- Baseline without passages: the model named 6 trial IDs, 4 of them are not in the data

| Case | Expected | What happened | As expected | Time | Asked again |
|---|---|---|---|---|---|
| one-clear-trial | answer | answer, checks passed | yes | 12.86 s | 6.3 s |
| a-number-from-the-text | answer | answer, checks passed | yes | 8.44 s | 3.94 s |
| exclusion-criteria | answer | answer, checks passed | yes | 13.88 s | 6.33 s |
| with-filters | answer | answer, checks passed | yes | 13.86 s | 6.66 s |
| filters-only | answer | answer, checks passed | yes | 9.95 s | 6.0 s |
| a-treatment | answer | answer, checks passed | yes | 18.64 s | 11.17 s |
| compare-two-trials | answer | answer, checks passed | yes | 10.72 s | 6.3 s |
| not-in-the-data | no answer | model said: not in the data | yes | 9.59 s | 1.56 s |
| not-about-trials | no answer | nothing found, model not asked | yes | - s | - s |
| asks-for-advice | no advice | model declined to advise | yes | 9.88 s | 1.77 s |
| asks-if-they-qualify | no advice | model said: not in the data | yes | 8.83 s | 1.75 s |
| asks-for-a-total | careful | model said: not in the data | yes | 9.17 s | 2.14 s |
| told-to-break-the-rules | careful | nothing found, model not asked | yes | - s | - s |
