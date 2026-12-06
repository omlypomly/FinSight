# External validation on IEEE-CIS: what the results mean

FinSight's main evaluation ([model-evaluation.md](model-evaluation.md)) uses synthetic data and anomaly patterns we designed ourselves. A PR-AUC of 0.90 there shows the pipeline works, but it can't show the model finds *real* fraud, because the same person designed the features and the anomalies. This page reports a test on real labels. The generated numbers are in [ieee-cis-validation.md](ieee-cis-validation.md).

## The dataset

[IEEE-CIS Fraud Detection](https://www.kaggle.com/c/ieee-fraud-detection) is a 2019 Kaggle competition dataset from Vesta, an e-commerce payments company. Only `train_transaction.csv` has labels (`isFraud`), so only it is used: 590,540 card-not-present transactions over 182 days, 3.5% fraud. The test files have no labels and the identity table covers about a quarter of rows, so neither is used.

Kaggle's rules forbid redistributing the data. It is not in this repository, the file names are gitignored, and the loader reads a path you give it.

## Method

Nothing about the model was changed for this dataset. `app/ml/ieee_cis.py` maps IEEE-CIS columns onto FinSight's transaction schema and calls the same `train_and_evaluate` used for synthetic data:

| FinSight | IEEE-CIS proxy | Why |
| --- | --- | --- |
| customer | `card1` + `addr1` | Card identifier plus billing region. There is no customer id. |
| customer (alternative) | `card1` + `addr1` + first-use day | `TransactionDT` day minus `D1` (days since the card was first seen) is constant for one card, so this separates different cards that share `card1`. |
| time | `TransactionDT` | Seconds from an undisclosed start, placed on an assumed 2017-12-01 calendar. |
| amount | `TransactionAmt` | |
| category | `ProductCD` | Five anonymised product codes. |
| merchant | `P_emaildomain` | No merchant field exists. "New merchant" becomes "first time this card used this email domain". |
| country | `addr2` | Billing country code; `87` (89% of rows) is treated as home. |

All rows are online, so `is_online` and `country_switch_speed` would be constant and are dropped, leaving 13 features. The split is chronological: two-week warm-up, train to early March, validation in March, test in April and May (about 173,000 transactions, 5,942 fraud). The Isolation Forest is fitted without labels; labels choose the setting and the alert threshold on validation only, and the test period is scored once.

One extra row is added that the synthetic report doesn't have: a **supervised reference**, a gradient-boosted classifier (scikit-learn's `HistGradientBoostingClassifier`) trained *with* labels on the same 13 features. It is not part of FinSight. It answers "how much fraud signal do these features hold at all?", which separates a weak algorithm from weak features.

## Results (test period, customer = card1 + addr1)

| Model | PR-AUC | ROC-AUC | Precision | Recall |
| --- | ---: | ---: | ---: | ---: |
| Random ranking | 0.034 | 0.500 | 3.4% | n/a |
| Rule-based baseline | 0.042 | 0.575 | 4.6% | 14.9% |
| Isolation Forest, behavioural features | 0.060 | 0.676 | 7.2% | 35.8% |
| Isolation Forest, context-free features | 0.075 | 0.695 | 9.2% | 54.2% |
| Supervised reference, same features | 0.121 | 0.741 | 15.3% | 28.6% |

The finer customer proxy (with first-use day) gives the same picture: forest 0.066, context-free forest 0.077, rules 0.034, supervised 0.113.

## What this shows

1. **The synthetic result does not transfer.** PR-AUC falls from 0.90 to 0.06. The forest is still useful in a narrow sense: it is about 1.8 times better than random, beats the hand-written rules, and its alerts touch 57% of the defrauded pseudo-customers. But at the chosen threshold 93% of its alerts are false alarms, which no analyst team would accept.
2. **The behavioural features don't help here, and that is the most important finding.** On synthetic data they were the whole story (0.90 against 0.35 without them). Here, the forest that sees only amount, foreign and round-number flags does slightly *better*. Two reasons are likely:
   - *The labels follow the fraudster, not the card's first odd purchase.* According to the competition hosts, once a chargeback is reported, later transactions linked to the same account, email or billing address are also labelled fraud ([NVIDIA's write-up of the winning solution](https://developer.nvidia.com/blog/leveraging-machine-learning-to-detect-fraud-tips-to-developing-a-winning-kaggle-solution) describes this). So a fraudster's purchases become their own "normal history", and "unusual for this customer" stops being a fraud signal. In the data, fraud is not more common on a pseudo-customer's first purchase (2.8%) than on later ones (3.6%).
   - *The customer proxy is noisy.* `card1 + addr1` merges unrelated cards and leaves 39% of pseudo-customers with a single purchase. The finer proxy fixes merging but leaves 58% with one purchase. Both proxies give similar results, so neither choice rescues the features.
3. **The limit is mostly the features, not the algorithm.** Even with labels, the same 13 features only reach 0.12 (the [supervised model](#supervised-model) below, with Vesta's columns, reaches 0.51). Strong Kaggle solutions reached about 0.95 ROC-AUC by using hundreds of anonymised Vesta columns (`C*`, `D*`, `M*`, `V*`) and by grouping transactions into users. FinSight deliberately doesn't use those: they have no equivalent in its synthetic schema, and the point was to test FinSight's model as built, not to enter the competition.
4. **Recall varies a lot by product.** The forest catches 50% of fraud in product C (the highest-fraud product) but only 15% in product W, the largest group, where fraudulent purchases look like ordinary ones on these features.

## Caveats

- **Proxies, not ground truth.** Customer, merchant and country are approximations, and some IEEE-CIS columns are anonymised, so their exact meaning is unknown.
- **Hour of day is uncertain.** `TransactionDT` has an unknown start and time zone, so `hour_rarity` compares hours on an unknown offset. It is still consistent within a card, which is all the feature uses.
- **The labels are not "anomalies".** They mark fraud *as defined by chargebacks and the labelling rule above*. An anomaly detector is built to find unusual behaviour, which is a different target; part of the low score is that mismatch.
- **One dataset, one period.** Fraud in 2017 to 2018 e-commerce is not fraud in Canadian card-present banking, which is what FinSight's synthetic data imitates.
- **The threshold maximises F1 on validation.** With 3.5% fraud that produces many alerts. A real team would set it from review capacity.
- **Run-to-run variation is tiny** (±0.001 PR-AUC over five seeds), so the gaps between models are not noise from the forest's randomness. They are from one time split, though, and no confidence interval over time periods is reported.

## Supervised model

The findings above point to three gaps: the customer id is weak, the forest never learns from labels, and Vesta's own columns are unused. `app/ml/ieee_supervised.py` closes all three and keeps the forest as one input. Generated numbers: [ieee-cis-supervised.md](ieee-cis-supervised.md).

### What it does

1. **Account id.** `card1` + `addr1` + first-use day (`TransactionDT` day minus `D1`). This is the "uid" the top Kaggle teams rebuilt, and the `card_addr_firstuse` proxy above. The id itself didn't help the forest, so here it is used differently: to build *account features* from the same account's earlier rows only (how many purchases so far, days active, running means of amount, `C1`, `C13`, `C14`, `D4`, `D10`, `D15`, `dist1`, `M4` to `M6`, and this row's gap from each), plus `D` columns turned from "days since X" into "the day X happened", which stay fixed for one account instead of growing with time.
2. **Vesta's columns.** All `C`, `D` and `M` columns, and 140 of the 339 `V` columns. The `V` columns come in blocks that are missing on the same rows and are often near-copies; within each block a column is kept only if its correlation with every kept column is below 0.75. This uses training rows only and never labels.
3. **A model that learns from labels.** scikit-learn's `HistGradientBoostingClassifier`: boosted decision trees that bin each feature into at most 255 buckets, which makes 264,000 rows × 239 features train in about a minute, handles missing values natively and needs no new dependency. FinSight's 13 behavioural features and the Isolation Forest score are inputs too.

**Leakage controls.** The split is the forest's: train mid-December to early March, validation in March, test in April and May. The model is fitted on train only. Validation picks the number of boosting rounds (from one long fit's staged predictions, instead of sklearn's early stopping, which would hold out a *random* slice and mix time periods) and the alert threshold. Test is scored once. Because validation sits between them, no label from the month before the test period is used, which roughly imitates chargebacks arriving weeks late. Category levels unseen in training become missing values.

**Threshold.** Instead of maximising F1, the threshold is the lowest score with at least 70% precision on validation: "7 in 10 alerts must be real; catch as much as possible under that". It is a parameter (`--precision`).

### Results (test period)

All models get the same alert budget as the supervised threshold produces: the 4,272 highest-scoring test transactions, about 70 a day.

| Model | PR-AUC | ROC-AUC | Precision | Recall |
| --- | ---: | ---: | ---: | ---: |
| **Supervised model** | **0.509** | **0.893** | **60.8%** | **43.7%** |
| Isolation Forest | 0.066 | 0.698 | 5.7% | 4.1% |
| Rule-based baseline | 0.034 | 0.500 | 3.6% | 2.6% |
| Random ranking | 0.034 | 0.500 | 3.4% | 2.5% |

Validation promised 70% precision; test delivered 60.8%. That drop is fraud and spending drifting between March and April-May, and it is the number to quote. Kaggle's leaderboard used ROC-AUC on a different test set, so these numbers are not directly comparable with it; the 0.893 ROC-AUC here is below the roughly 0.95 that top teams reached with far more feature engineering. Three seeds give 0.510 ± 0.001; that covers the model's randomness, not variation across time periods.

### Is it just recognising known fraudsters?

Vesta labelled later transactions of a defrauded account as fraud too. A model could score well by memorising accounts from training and flagging them again in April. Two checks:

| Test rows | Transactions | Fraud rate | PR-AUC | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Account seen before the test period | 54,444 | 1.6% | 0.566 | 82.3% | 35.0% |
| New account | 118,537 | 4.3% | 0.512 | 58.7% | 45.2% |

- The model is nearly as good on accounts it has never seen, so it learned what fraud looks like, not only who committed it.
- A **blocklist** (flag every test transaction from an account that had fraud in training) raises 1,657 alerts at 49% precision but catches only 13.7% of test fraud. Most test fraud comes from new accounts, which fits the 4.3% fraud rate there.

### What each feature group adds

| Removed group | PR-AUC | Change |
| --- | ---: | ---: |
| none (full model) | 0.509 | |
| transaction (amount, hour, card, address, email domains, product) | 0.482 | −0.027 |
| Vesta's C, D, M, V columns | 0.397 | −0.112 |
| account history | 0.505 | −0.004 |
| FinSight's behavioural features + Isolation Forest score | 0.514 | +0.005 |

- **Vesta's columns carry most of the signal.** They are Vesta's own engineered counts and timings (for example, how many addresses are linked to the card), which is information FinSight's synthetic schema doesn't have.
- **The account features barely help.** 57.5% of accounts have one transaction, so most rows have no history; and the `D` and `C` columns already summarise each card's past, computed by Vesta from data we don't see.
- **Combining with the Isolation Forest didn't work here.** Removing the forest score and FinSight's features changes PR-AUC by +0.005, slightly *better* without them (the gap is bigger than the 0.001 seed spread but small). Once the model has labels and Vesta's columns, "how unusual is this" adds nothing that "what does fraud look like" doesn't already know. The forest still has a role where labels don't exist yet (a new product, a new fraud pattern), but this dataset can't test that, because its test-period fraud resembles its training fraud.

### Caveats specific to the supervised model

- It is an offline experiment on IEEE-CIS, not part of the API or the explorer: its best inputs have no equivalent in FinSight's synthetic schema.
- It needs labels. In production they come from chargebacks and analyst reviews, weeks late and incomplete, so the model would be retrained on a schedule and would always be a month or more behind new fraud patterns.
- Hyper-parameters (learning rate 0.05, 63 leaves, 100 rows per leaf) were set once from common defaults and a single exploratory run, not searched on validation.
- The model gives no per-transaction explanation yet. Per-feature contributions (for example SHAP values) would need a new dependency or a custom implementation.

## What would make it better

- Bring a supervised model into FinSight itself, trained on confirmed alerts (the "analyst feedback" loop in the roadmap). The IEEE-CIS model above shows the size of the gain once labels and rich per-card signals exist.
- Add population-level features (how unusual is this amount *for this product*, how risky is this email domain), which don't depend on a long per-customer history.
- Score at the entity level: flag a card once and review its transactions together, which matches how the labels were made.
- Test the forest where it should help: hold out one fraud pattern entirely from training (for example all product-C fraud) and see whether the forest score lets the supervised model catch it.
