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
3. **The limit is mostly the features, not the algorithm.** Even with labels, the same 13 features only reach 0.12. Strong Kaggle solutions reached about 0.95 ROC-AUC by using hundreds of anonymised Vesta columns (`C*`, `D*`, `M*`, `V*`) and by grouping transactions into users. FinSight deliberately doesn't use those: they have no equivalent in its synthetic schema, and the point was to test FinSight's model as built, not to enter the competition.
4. **Recall varies a lot by product.** The forest catches 50% of fraud in product C (the highest-fraud product) but only 15% in product W, the largest group, where fraudulent purchases look like ordinary ones on these features.

## Caveats

- **Proxies, not ground truth.** Customer, merchant and country are approximations, and some IEEE-CIS columns are anonymised, so their exact meaning is unknown.
- **Hour of day is uncertain.** `TransactionDT` has an unknown start and time zone, so `hour_rarity` compares hours on an unknown offset. It is still consistent within a card, which is all the feature uses.
- **The labels are not "anomalies".** They mark fraud *as defined by chargebacks and the labelling rule above*. An anomaly detector is built to find unusual behaviour, which is a different target; part of the low score is that mismatch.
- **One dataset, one period.** Fraud in 2017 to 2018 e-commerce is not fraud in Canadian card-present banking, which is what FinSight's synthetic data imitates.
- **The threshold maximises F1 on validation.** With 3.5% fraud that produces many alerts. A real team would set it from review capacity.
- **Run-to-run variation is tiny** (±0.001 PR-AUC over five seeds), so the gaps between models are not noise from the forest's randomness. They are from one time split, though, and no confidence interval over time periods is reported.

## What would make it better

- Add a supervised or semi-supervised model to FinSight itself, trained on confirmed alerts. The reference row shows labels roughly double PR-AUC on the same features. In the product this would be the "analyst feedback" loop in the roadmap.
- Add population-level features (how unusual is this amount *for this product*, how risky is this email domain), which don't depend on a long per-customer history.
- Score at the entity level: flag a card once and review its transactions together, which matches how the labels were made.
