# FinSight

**Machine-learning fraud detection that explains every alert.** FinSight scores card transactions for anomalies, shows analysts *why* each one was flagged, and is evaluated honestly: on synthetic data and on 590,540 real transactions with fraud labels.

[![CI](https://github.com/omlypomly/finsight/actions/workflows/ci.yml/badge.svg)](https://github.com/omlypomly/finsight/actions/workflows/ci.yml)
![React](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-4169E1?logo=postgresql&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-3F4F75?logo=plotly&logoColor=white)

![FinSight overview: a quant-style daily spend chart with the model's alerts per day, beside the queue of alerts that need review](docs/images/hero-overview.png)

## Results

| Data | Model | PR-AUC | Random ranking | What it means |
| --- | --- | ---: | ---: | --- |
| Synthetic (held-out May–Jun) | Isolation Forest, behavioural features | **0.899** | 0.009 | 92.5% of alerts are real anomalies; a rule-based baseline scores 0.311 |
| [IEEE-CIS](https://www.kaggle.com/c/ieee-fraud-detection), real fraud (held-out last ~2 months) | Same Isolation Forest | 0.060 | 0.034 | The synthetic result **does not** carry over (see [the research story](#the-research-story-090--006--051)) |
| IEEE-CIS, real fraud | Supervised gradient boosting | **0.509** | 0.034 | **15× random**; 60.8% precision and 43.7% recall at ~70 alerts a day |

PR-AUC is used instead of accuracy because fraud is rare: a model that flags nothing is 99% "accurate" on the synthetic data. All splits are chronological (train on the past, test on the future), and the test period is scored once. For 94% of flagged synthetic test anomalies, the explanation's top reason matches the injected pattern.

**Running it like a fraud team** ([details](#running-it-like-a-fraud-team)):

| Question | Answer (synthetic test months) |
| --- | --- |
| What does the F1 threshold cost? | It leaves **$153,078** of fraud unalerted. Capping analysts at 10 alerts a day leaves $18,898; minimising $15 per review plus missed dollars leaves $4,878, at 13.7 alerts a day |
| Do analyst verdicts beat the unsupervised model? | Only with random audits: **0.90 to 0.93** PR-AUC over 5 simulated analyst teams (forest 0.899). Verdicts on alerts alone give 0.63 to 0.85, because of selection bias |
| Would we notice if the data broke? | A units bug (amounts sent in cents) shows up at once: score PSI **6.3**, alert rate 0.8% to 6.0%. 30% inflation barely registers, because every amount feature is relative |
| Can it score a payment live? | Yes: **59 ms** median with a full Shapley explanation, and live scores match the batch scores exactly (same feature code) |

## Key features

<table>
<tr>
<td width="50%" valign="top">
<b>Alert queue with reasons</b><br>
Every flagged purchase, highest score first, tagged with the three features that pushed its score up most.<br><br>
<img src="docs/images/alerts.png" alt="Alert queue: flagged purchases with the model's top three reasons">
</td>
<td width="50%" valign="top">
<b>"Why this score" (Shapley values)</b><br>
Each score is split into one contribution per feature, starting from a typical purchase. The parts add up exactly to the score.<br><br>
<img src="docs/images/anomaly.png" alt="Anomaly assessment panel: contributions from a typical purchase to this one">
</td>
</tr>
<tr>
<td width="50%" valign="top">
<b>Analyst verdicts and the reporting centre</b><br>
Confirm or dismiss each alert. The Reports page turns verdicts into weekly precision, fraud dollars caught, the open backlog and an estimate of missed fraud from random audits, with a downloadable weekly briefing.<br><br>
<img src="docs/images/reports.png" alt="Reports: weekly alerts and verdicts, confirmed precision and the missed-fraud estimate">
</td>
<td width="50%" valign="top">
<b>Threshold by capacity or cost</b><br>
Choose how many alerts analysts can handle, or what a review costs, and see precision, recall and fraud dollars missed on the test months.<br><br>
<img src="docs/images/lab-threshold.png" alt="Threshold tool: precision and recall against alerts per day, with the chosen cut-off">
</td>
</tr>
<tr>
<td width="50%" valign="top">
<b>Monitoring: drift, backtest, stress tests</b><br>
Population Stability Index for the score and every feature by month, a rolling monthly retrain against the frozen model, and two what-ifs (<a href="docs/images/lab-feedback.png">feedback loop</a>).<br><br>
<img src="docs/images/lab-monitoring.png" alt="Monitoring: PSI by month with watch and shift bands, backtest and stress tests">
</td>
<td width="50%" valign="top">
<b>Live scoring</b><br>
Score any payment against the customer's history up to that moment, with its Shapley breakdown and server latency.<br><br>
<img src="docs/images/lab-scoring.png" alt="Live scoring form and the score's explanation">
</td>
</tr>
<tr>
<td width="50%" valign="top">
<b>Model lab</b><br>
An interactive map of every AI component, with a PR-AUC leaderboard, confusion matrix, recall by fraud pattern and ablations (<a href="docs/images/lab.png">summary</a> · <a href="docs/images/lab-diagnostics.png">diagnostics</a>).<br><br>
<img src="docs/images/lab-pipeline.png" alt="Model lab: pipeline map from data to features, models, explainer and evaluation">
</td>
<td width="50%" valign="top">
<b>Transaction explorer</b><br>
Search, filters, sorting and CSV export over 119k transactions, with a risk column and filters kept in the URL (<a href="#transaction-explorer">details</a>).<br><br>
<img src="docs/images/explorer.png" alt="Transaction explorer with filters, risk scores and a detail drawer">
</td>
</tr>
</table>

**Under the hood**

- **No leaks from the future.** All 15 behavioural features are causal: a purchase only sees that customer's earlier purchases. A test adds a later transaction and checks that no earlier feature changes, and it caught a real leak during development.
- **Labels kept away from the model.** Ground-truth labels live in their own table that the API never exposes, and a test checks that the unsupervised model gives identical scores with the labels removed.
- **Baselines and failures reported.** Every model is compared with random ranking and a rule baseline, and the weak spots (amount spikes, travel false alarms, features that add nothing on real data) are documented, not hidden.
- **No training/serving skew.** Live scoring runs the exact feature code used in training, and a test checks live scores equal the stored batch scores.
- **Tested.** 180 backend tests, 65 frontend unit tests and 9 Playwright browser tests. CI loads a dataset into a real PostgreSQL service, trains the model, checks the Alembic migrations match the models, then starts the whole Docker stack and clicks through it.

## The research story: 0.90 → 0.06 → 0.51

1. **It looked great on synthetic data.** The Isolation Forest, using features that compare each purchase with that customer's own history, reached 0.90 PR-AUC on five injected fraud patterns, about 3× a rule baseline.
2. **It collapsed on real fraud.** The same pipeline on the IEEE-CIS dataset (590,540 real e-commerce transactions with chargeback labels) scored 0.06, only 1.8× better than random.
3. **Diagnosing why.** Most pseudo-customers had one or two transactions, so the behavioural features had no history to compare with; a forest without them actually did better (0.075). A supervised model given the same features and the labels still only reached 0.12, which showed the limit was the **features, not the algorithm**. The synthetic result was also optimistic by design: the same person wrote the fraud patterns and the features that detect them.
4. **Fixing what could be fixed.** Rebuilding account ids the way top Kaggle teams did (card + address + the day the card was first used), adding each account's earlier-purchase history and Vesta's anonymised columns, and training a supervised `HistGradientBoostingClassifier` on the same chronological split gave **0.51**. It does about as well on brand-new accounts (0.51) as on accounts seen before (0.57), so it is not just memorising known fraudsters.
5. **Reporting what didn't work.** The ablation shows Vesta's columns carry most of the signal, while FinSight's own behavioural features and the Isolation Forest score add nothing measurable on this data. Validation promised 70% precision; the test period delivered 60.8%, because fraud drifts over time. That lower number is the one quoted.

Full write-ups: [external validation](docs/external-validation.md), [synthetic evaluation report](docs/model-evaluation.md), [IEEE-CIS forest report](docs/ieee-cis-validation.md), [supervised model report](docs/ieee-cis-supervised.md).

**Contents:** [Running it like a fraud team](#running-it-like-a-fraud-team) · [Methodology](#synthetic-data-methodology) · [Anomaly detection](#anomaly-detection) · [Limitations](#limitations) · [Architecture](#architecture) · [Getting started](#getting-started) · [API](#api) · [Transaction explorer](#transaction-explorer) · [Interface details](#interface-details) · [Feature status](#feature-status) · [Roadmap](#roadmap)

## Running it like a fraud team

Milestones 1 to 4 built a detector and measured it against hidden labels. A bank's fraud team works differently: analysts review alerts, the truth arrives only through their verdicts, staff time is limited, and the model has to keep working for months after training. Milestone 5 adds those parts. Every number below comes from the default dataset; the full reports are [feedback-loop.md](docs/feedback-loop.md), [monitoring.md](docs/monitoring.md) and the threshold section of [model-evaluation.md](docs/model-evaluation.md).

### Analyst verdicts and the reporting centre

Each alert in the queue has **Fraud** and **Not fraud** buttons (`PUT /api/alerts/{id}/review`, undo with `DELETE`). Verdicts live in their own `alert_reviews` table, apart from the hidden ground truth, and survive retraining because they belong to the transaction, not to a model run.

There are no real analysts, so `python -m app.ml.review_sim` simulates a team: up to 25 alerts a day, highest score first (a backlog carries over), a 5% chance of waving real fraud through, a 0.2% chance of wrongly confirming a normal purchase, and **10 random audits a day** of purchases the model did *not* flag. Simulated verdicts are marked `simulated` and never overwrite one typed in the UI. Fraud-detection research uses the same approach when real feedback isn't available.

The **Reports** page uses only what a team could actually measure: alerts, verdicts and audits, never the hidden labels. Confirmed precision is easy (83% of reviewed alerts were fraud). Recall is not, because nobody looks at what the model let through. The audits fix that: the fraud rate among audited purchases, times the number of unflagged purchases, estimates the fraud that slipped past, with a 95% Wilson interval because audits are few.

| Simulated team (seed) | Audit fraud found | Estimated missed | 95% interval | True missed (hidden labels) |
| --- | ---: | ---: | --- | ---: |
| 0 | 8 of 1,740 | 516 | 262 to 1,016 | 262 |
| 1 | 6 of 1,740 | 387 | 178 to 843 | 262 |
| 2 | 13 of 1,740 | 839 | 491 to 1,431 | 262 |
| 3 | 7 of 1,740 | 452 | 219 to 930 | 262 |

The estimate is honest about its uncertainty but **biased upwards**: with only 0.23% of unflagged purchases being fraud, a 0.2% analyst error rate on audits produces about as many false "fraud" verdicts as real ones. That is a real lesson about measuring rare events, and why banks double-check audit findings. `GET /api/reports/briefing.md` downloads a one-page weekly briefing in Markdown.

### Choosing the threshold by capacity or cost

The original threshold maximised F1, which treats a missed fraud and a false alarm as equally bad and ignores how many alerts people can work. Training now reports three policies, each chosen on the validation month and measured once on the test months (`app/ml/threshold.py`):

| Policy (chosen on April) | Alerts a day | Precision | Recall | Fraud $ missed | Total cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Best F1 (live default) | 5.0 | 92.5% | 79.1% | $153,078 | $157,668 |
| Capacity: at most 10 alerts a day | 9.2 | 57.4% | 90.5% | $18,898 | $27,358 |
| Cost: $15 per review + every missed dollar | 13.7 | 40.0% | 93.3% | $4,878 | **$17,388** |

F1 looks best on paper and is the most expensive policy by far, because the frauds it misses include large amount spikes. Training stores an **operating curve** (alert, true-positive and dollar counts at about 160 cut-offs) so the Model lab's Threshold tab can redo the choice in the browser for any capacity or review cost, without labels or transactions leaving the server. `python -m app.ml.cli --threshold-policy capacity --alerts-per-day 10` makes a choice live.

### Learning from the verdicts (feedback loop)

`python -m app.ml.feedback` trains a small gradient-boosting model (scikit-learn's `HistGradientBoostingClassifier`, settings fixed in advance) on the verdicts given **before** the test period, with the analysts' mistakes included, and scores the test months once against the hidden truth. It repeats this with 5 simulated analyst teams to show the spread.

| Ranking (test PR-AUC) | Mean | Range over 5 teams |
| --- | ---: | --- |
| Isolation Forest (no labels) | 0.899 | 0.899 |
| Supervised, verdicts on alerts only | 0.778 | 0.626 to 0.847 |
| Supervised, verdicts on alerts + random audits | 0.919 | 0.902 to 0.934 |
| Same, without the forest score as an input | 0.937 | 0.929 to 0.944 |
| Rank blend of the supervised model and the forest | 0.930 | 0.919 to 0.935 |

The interesting row is the second. Trained only on alert verdicts, the model only ever sees purchases the forest already found suspicious, so it learns to tell fraud from false alarms *within the alerts* and has no idea what the other 99% of purchases look like. This is **selection bias**, the classic trap of feedback loops, and its learning curve can even go down as verdicts pile up. A few random audits a day show the model what normal looks like and fix it. The caveat: the test months contain the same five patterns the analysts already labelled, which flatters every supervised model. A new fraud pattern would have no verdicts yet, which is what the unsupervised forest is for, and why the blend keeps it.

### Monitoring: drift, backtest and stress tests

`python -m app.ml.monitor` produces what model-risk rules such as OSFI's guideline E-23 expect for a model in use: evidence that it still fits the data. It stores a report in `monitoring_reports` (served by `/api/monitoring`).

- **Drift without labels.** The Population Stability Index (PSI) compares each month's distribution of the score and of every feature with the training period, in bins cut at the training deciles. Below 0.1 is stable, 0.1 to 0.25 worth watching, above 0.25 a shift. The score stays stable after January (0.001 to 0.037), but `merchant_is_new` drifts steadily to 0.25 by June. Nothing changed in the world: as customers build up history, fewer purchases are at a merchant they have never used. The features drift on their own, which argues for retraining on a schedule even when the score looks fine.
- **Rolling backtest.** Each month the forest is refitted on everything before the previous month, which sets its threshold, then scored once. On this stationary data a monthly retrain matches the frozen model (May 0.903 vs 0.903, June 0.899 vs 0.893), so retraining is cheap insurance, not a fix for a problem that exists here.
- **Stress tests.** The synthetic data never drifts by itself, so two what-ifs check the monitor would notice:

| From 1 May | Score PSI | Alert rate | Precision | PR-AUC |
| --- | ---: | ---: | ---: | ---: |
| As generated | 0.03 | 0.8% | 92.5% | 0.899 |
| Inflation: every amount +30% | 0.03 | 0.8% | 91.4% | 0.870 |
| Pipeline bug: amounts sent in cents (×100) | **6.27** | **6.0%** | 12.6% | 0.624 |

Inflation barely registers because the amount features are ratios to the customer's own history. The units bug is caught on the first day by the score PSI and the alert rate, long before anyone could count the extra false alarms.

### Real-time scoring

`POST /api/score` takes one payment (customer, merchant, amount, time, channel, country) and returns its score, whether it would raise an alert, the top reasons and the full Shapley breakdown. Nothing is stored. The risk with a live endpoint is **training/serving skew**: a second, slightly different feature implementation that feeds the model inputs it never saw in training. FinSight has no second implementation. It reads the customer's earlier debits with one indexed query, appends the new payment, runs the same `build_features` as training and keeps the last row, which works because every feature is causal. A test scores stored purchases this way and checks they get exactly their batch scores.

`python -m app.ml.realtime` measures it on 300 stored purchases: **59 ms median, 74 ms p95** with an explanation and 37 ms without, and a maximum difference from the batch scores of 0. Explaining one payment used to take 380 ms, because the Shapley code called the 300-tree forest once per feature order; for a single row it now scores all 24 orders in one call. Only purchases before the payment's time count as history, so any moment can be replayed.

## Synthetic data methodology

All data is synthetic and fictional: merchant names are invented and customers are IDs with no personal details. The generator is seeded, so the same settings always produce the same dataset.

**Customers.** Each customer gets one of five personas (student, young professional, family, retiree, high earner). The persona sets income, rent, how often they shop, their category mix and how often they travel. Each customer then gets personal noise on top: their own spend scale, category preferences, activity level and a short list of favourite merchants.

**Normal spending.**
- Daily purchase counts follow a Poisson distribution, higher on weekends for most personas.
- Amounts are log-normal per category (most purchases are small, a few are large), scaled by the customer's spend level.
- Times follow a daily rhythm per category: coffee in the morning, dining at lunch and dinner, online shopping late in the evening.
- About 93% of purchases go to the customer's favourite merchants, with a Zipf-like preference (people are habitual), and 7% go somewhere new.

**Recurring flows.** Biweekly payroll (monthly pension for retirees) as credits, rent or mortgage on the 1st at a fixed amount, utilities on a fixed day with heating bills peaking in winter, and subscriptions at a fixed price on a fixed day.

**Budget calibration.** Amounts are sampled per category, independently of income, so without a correction a student could spend three times what they earn. Each customer gets a target of 60% to 105% of their disposable income. The generator reaches it mainly by dropping purchases rather than shrinking every amount, so a coffee still costs about $6. The result is a median spend-to-income ratio close to 1, with students running slightly over budget.

**Legitimate edge cases (not labelled).** Customers take trips, domestic and abroad, and spend in person there. They also make a few large legitimate purchases. These exist on purpose, so a model can't score well by flagging "anything foreign" or "anything big".

### Injected anomalies (ground truth)

About 1% of transactions are injected anomalies, grouped into events. Each event is one realistic pattern for one customer:

| Type | Pattern |
| --- | --- |
| `amount_spike` | One purchase 15 to 45 times the customer's usual amount in that category |
| `card_testing` | 4 to 10 tiny online charges minutes apart at an unfamiliar merchant, often followed by one large purchase |
| `impossible_travel` | An in-store purchase abroad within 3 hours of an in-store purchase at home |
| `unusual_hour` | A high-value online purchase at an unfamiliar merchant between 01:00 and 05:00 |
| `account_takeover` | 2 to 5 round-number charges at money-service merchants (gift cards, crypto, transfers) in quick succession |

**Why labels live in a separate table.** The `transactions` table holds only features. Labels go in `anomaly_labels`, which the API never exposes. The detector reads `transactions` only, and evaluation code joins the labels back in. That makes label leakage, where a model accidentally sees the answer, much harder to cause by mistake.

**Why inject labelled anomalies at all?** The planned detector is unsupervised (it learns what "normal" looks like). Without ground truth there would be no honest way to report precision, recall or which anomaly types it misses. The labels make the evaluation below possible.

## Anomaly detection

Run `python -m app.ml.cli` to train. It reads the transactions from the database, builds features, fits and selects the model, evaluates it, saves the fitted model to `backend/artifacts/`, and writes a score for every debit to `anomaly_scores`. With `--report PATH` it also writes a Markdown report; the one for the default dataset is [docs/model-evaluation.md](docs/model-evaluation.md).

### 1. Features: compare each purchase with the customer's own past

"$900" is not unusual in general. It is routine for one customer's rent and wildly out of character for another's coffee. So every feature compares a purchase with **that customer's own earlier history** (15 features in total, all listed in the report):

| Group | Features |
| --- | --- |
| Amount | log amount; amount vs. the customer's typical amount in this category, and overall (log ratio to a geometric mean) |
| Habit | how rarely they buy at this time of day, how rarely in this category |
| Novelty | first purchase at this merchant; first purchase in this country; abroad; online; round amount |
| Velocity | purchases in the last hour and last 24 hours; at this same merchant in the last hour; minutes since the previous purchase |
| Travel | `1 / (1 + hours)` since an in-store purchase in a *different* country (high means physically implausible) |

**Every feature is causal**: a purchase at time *t* only sees that customer's purchases before *t*. That matches how a real system scores a payment as it happens, and it prevents leakage from the future. A test adds a later transaction and checks that no earlier feature changes. That test caught a real leak during development: category rarity was smoothed by "the number of categories in the dataset", which a future purchase could change. Features are computed with vectorised pandas/NumPy (about 0.3 s for 113k purchases); per-customer time windows use one `searchsorted` over an offset number line instead of a Python loop.

### 2. Model: Isolation Forest

An Isolation Forest builds random trees that split the data on a random feature at a random cut point until every row is alone in a leaf. Unusual rows are **easy to isolate**: a $4,000 purchase at a new merchant at 3 AM is separated in a few cuts, a $6 morning coffee needs many. The anomaly score comes from the average path length.

It suits this problem because it is **unsupervised**. Real fraud labels arrive late (chargebacks take weeks) and are incomplete, so the forest learns only what normal looks like, and the labels are used only to evaluate it. A test checks this: refitting the forest with the labels removed gives exactly the same scores. It also needs no feature scaling (it splits one feature at a time) and trains in about a second.

### 3. Evaluation: a chronological split

A random split would tune the model on March and test it on February, which is the future predicting the past. The split is by time instead:

| Split | Dates (default data) | Purpose |
| --- | --- | --- |
| Warm-up | Jan 1 to 14 | Customers have almost no history yet. Scored but not trained on |
| Train | Jan 15 to Mar 31 | Fit the forest. No labels used |
| Validation | April | The only place labels are used: pick settings (`max_samples`, `max_features`) and the alert threshold (best F1) |
| Test | May and June | Touched once, for the final numbers |

The headline metric is **PR-AUC** (average precision). With 1% anomalies, ROC-AUC looks excellent for almost any model because it rewards ranking the 99% normal purchases correctly; even the rule baseline gets 0.76. PR-AUC measures the quality of the alert queue an analyst would actually work through. A random ranking scores 0.009.

### 4. Results (test set, May and June)

| Model | PR-AUC | Precision | Recall | Alerts | False alarms |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Isolation Forest, behavioural features** | **0.899** | **92.5%** | 79.1% | 306 | 23 |
| Isolation Forest, context-free features only | 0.350 | 27.0% | 57.3% | 758 | 553 |
| Rule-based baseline (4 hand-written rules) | 0.311 | 29.9% | 59.5% | 712 | 499 |

Refitting with 5 random seeds gives 0.897 ± 0.005, so the result is not a lucky seed. The forest raised at least one alert for 106 of 132 anomaly events (80%).

**What the comparison shows.** The context-free forest sees only the raw purchase (amount, online, abroad, round number). It is the same algorithm, and it is barely better than the rules. Almost all of the gain comes from the **behavioural features**, which is the main finding: *who* is spending matters more than *what* the purchase looks like.

**Where it fails** (per-type recall, forest vs. rules):

| Type | Forest | Rules |
| --- | ---: | ---: |
| `impossible_travel` | 100% | 100% |
| `account_takeover` | 87% | 31% |
| `card_testing` | 80% | 58% |
| `unusual_hour` | 74% | 91% |
| `amount_spike` | **29%** | **93%** |

The forest misses most **amount spikes**, which a one-line rule catches. A purchase that is 30× the customer's usual amount but ordinary in every other way is extreme on *one* feature only, and an Isolation Forest averages over random splits on all 15 features, so a single-feature outlier gets a modest score. Some spikes also land in a category where the customer has one or two past purchases, so "typical" is poorly estimated. Simply OR-ing in the amount rule raises recall to 86% but drops precision from 92% to 42%, so it is not a free fix.

Milestone 4 tried score-level fixes and kept none. Each candidate was combined with the forest (maximum or sum of training percentiles) and judged on validation PR-AUC:

| Combined with the forest | Validation PR-AUC | Test PR-AUC | Spike recall (test) |
| --- | ---: | ---: | ---: |
| Forest alone (current) | 0.855 | 0.899 | 29% |
| Max with "amount vs. category" tail score | 0.721 | 0.789 | 89% |
| Max with both amount-ratio tail scores | 0.671 | 0.696 | 93% |
| Max with the most extreme of all 15 features | 0.447 | 0.399 | 50% |
| Sum with the most extreme of all 15 features | 0.685 | 0.705 | 75% |

Every version catches more spikes but costs far more elsewhere, because the synthetic data has about 2,900 legitimate purchases at least 18 times a customer's usual amount (big trips, electronics), which look like spikes on amount alone. The honest conclusion is that amount spikes need more context than an amount ratio (merchant type, whether the customer has ever bought that kind of thing), not a different way of mixing scores. The explanations make the trade-off visible: when the forest flags a spike, its top reason is an amount feature (7 of 8 in the test period).

**False alarms** are mostly **travel** (12 of 23): real trips abroad look like the start of impossible travel. The generator includes legitimate trips and large purchases on purpose so a model can't score well by flagging "anything foreign" or "anything big".

### 5. External validation on real fraud labels (IEEE-CIS)

Synthetic anomalies we designed ourselves can't tell us how the model does on real fraud, so the same pipeline also runs on the [IEEE-CIS Fraud Detection](https://www.kaggle.com/c/ieee-fraud-detection) dataset: 590,540 real e-commerce transactions from Vesta with chargeback labels (3.5% fraud). Card number and billing region stand in for a customer, `TransactionDT` for time, and the split is again chronological.

| Test period (last ~2 months) | PR-AUC | Precision | Recall |
| --- | ---: | ---: | ---: |
| Random ranking | 0.034 | 3.4% | n/a |
| Rule-based baseline | 0.042 | 4.6% | 14.9% |
| Isolation Forest, behavioural features | 0.060 | 7.2% | 35.8% |
| Isolation Forest, context-free features | 0.075 | 9.2% | 54.2% |
| *Reference: supervised gradient boosting, same features* | *0.121* | *15.3%* | *28.6%* |

**The 0.90 from synthetic data does not carry over.** On real fraud the forest is about 1.8× better than random and beats the rules, but the behavioural features that made the difference on synthetic data do *not* help here: the context-free forest is better. Most pseudo-customers have one or two transactions, so there is little history to compare with, and IEEE-CIS fraud looks more like "an unusual purchase" than "unusual for this person". Even a supervised model that sees the labels only reaches 0.12 with these features, so the limit is mostly the features, not the algorithm. The full reasoning and caveats are in [docs/external-validation.md](docs/external-validation.md), and all numbers in [docs/ieee-cis-validation.md](docs/ieee-cis-validation.md).

**A supervised model on the same data reaches 0.51.** `app/ml/ieee_supervised.py` adds what the forest was missing: an account id rebuilt the way top Kaggle teams did it (`card1` + `addr1` + the day the card was first used, from `D1`), features describing each account's earlier purchases, Vesta's anonymised `C`, `D`, `M` and `V` columns, and labels. It is a scikit-learn `HistGradientBoostingClassifier` (no new dependency), with FinSight's behavioural features and the Isolation Forest score as extra inputs. Same chronological split; fitted on train, rounds and threshold chosen on validation, test scored once.

| Test period, same alert budget (4,272 alerts, ~70 a day) | PR-AUC | Precision | Recall |
| --- | ---: | ---: | ---: |
| **Supervised model** (threshold: 70% precision on validation) | **0.509** | **60.8%** | **43.7%** |
| Isolation Forest | 0.066 | 5.7% | 4.1% |
| Rule-based baseline | 0.034 | 3.6% | 2.6% |
| Random ranking | 0.034 | 3.4% | 2.5% |

It does about as well on brand-new accounts (PR-AUC 0.51) as on accounts seen before (0.57), so it is not just recognising known fraudsters; a blocklist of accounts with fraud in training catches only 13.7% of test fraud. The ablation is the honest part: Vesta's columns carry most of the signal (−0.11 PR-AUC without them), while the account-history features add almost nothing (−0.004) and **the Isolation Forest score and FinSight's behavioural features add nothing measurable** (removing them changes PR-AUC by +0.005). Details in [docs/external-validation.md](docs/external-validation.md#supervised-model) and [docs/ieee-cis-supervised.md](docs/ieee-cis-supervised.md).

To reproduce, download the data from Kaggle yourself (you must accept the competition rules, which forbid redistributing it, so it is not in this repository and is gitignored), then run:

```bash
cd backend
python -m app.ml.ieee_cis --data ~/Downloads/ieee-fraud-detection.zip --report ../docs/ieee-cis-validation.md   # ~2.5 min
```

```bash
python -m app.ml.ieee_supervised --data ~/Downloads/ieee-fraud-detection.zip --report ../docs/ieee-cis-supervised.md   # ~15 min on 4 cores
```

`--data` also accepts the unzipped folder or `train_transaction.csv`; `--nrows 100000` makes a quick run, and `--no-ablations` skips the per-group refits (about 3 times faster). `--precision 0.8` sets a different precision target for the alert threshold. Nothing is written to the database.

### 6. Explanations: why was this flagged?

Every alert comes with the model's own reasons. `app/ml/explain.py` splits each score into one contribution per feature with **Shapley values**, a method from game theory:

1. Start from a **typical purchase**: every feature at its training median (score 0.348).
2. Switch this purchase's real values in one at a time, in a random order, and record how much the score moves at each step.
3. Average each feature's moves over 24 orders (12 random orders, each also reversed, which cancels much of the sampling noise).

The contributions add up **exactly** to "this score minus the typical score", so nothing is hidden, and joint effects ("new merchant" *and* "7 purchases in an hour") are shared fairly between the features involved. Only `model.score` is called, so the method works for any model, and no new dependency is needed (the `shap` package implements the same idea). Two seeds pick the same top reason for 98% of rows.

They are computed at training time for the top 5% of scores (every alert plus near-misses, about 5,700 rows, 18 seconds), stored with the score, and served by `/api/alerts` and the detail panel.

**Do the reasons point at the right evidence?** For each flagged test anomaly, the top reason is compared with the features its injected pattern should affect (listed in `PATTERN_FEATURES` before looking at any explanation):

| Pattern | Flagged | Top reason fits | One of top 3 fits |
| --- | ---: | ---: | ---: |
| Card testing | 145 | 97.9% | 100% |
| Account takeover | 82 | 90.2% | 98.8% |
| Impossible travel | 31 | 100% | 100% |
| Unusual hour | 17 | 64.7% | 88.2% |
| Amount spike | 8 | 87.5% | 100% |

This is a sanity check, not proof: the features were designed with these patterns in mind. Unusual-hour alerts are the weakest, often explained by the amount instead of the hour, which matches how the pattern is built (a high-value purchase at night).

### ML design decisions

- **Scores, not labels, in the API.** `anomaly_scores` holds model output only, in its own table. The list, detail and export responses gain `anomaly_score` and `flagged`; tests still check that no label column or anomaly type name appears anywhere in a response.
- **Every run is kept.** `model_runs` stores each run's settings, split, threshold and metrics. Only the active run has scores, so the explorer never mixes two models.
- **Feature values are stored with each score**, so the detail panel can show what the model saw without recomputing a customer's whole history. Amber values in that list are a display rule (far from the customer's history); the "why this score" bars above them are the model's actual reasons.
- **Explanations are stored for the batch, computed for live payments.** The alert queue reads stored explanations, so it never loads the model. Only `POST /api/score` loads the model file, checks it belongs to the active run (a stale file gives a 503, not wrong scores), and caches it.
- **Schema changes go through Alembic.** `app/migrations/` holds a baseline revision and one per change since. Databases created before Alembic are stamped at the baseline and upgraded in place, and a test checks the migrations build exactly the schema the models describe.
- **Dependencies:** scikit-learn (which brings joblib) for the models, and Alembic for migrations. Playwright is a development dependency for the browser tests.

## Limitations

- The anomaly patterns are designed by hand. A model that detects them well has learned these five patterns, not real-world fraud, which is more varied and changes over time. **A PR-AUC of 0.90 here does not carry over to real data:** on the IEEE-CIS fraud dataset the same pipeline scores 0.06 (random: 0.034), and a supervised model that uses Vesta's own columns and labels reaches 0.51. It shows that the pipeline, features and evaluation work, not that this is a production fraud model.
- The features were designed by someone who knew which patterns were injected. That is a form of optimistic bias that a real team would not get; it is why the context-free comparison and the per-type failures matter more than the headline number.
- The live threshold still maximises F1 by default, to keep the headline numbers comparable with earlier milestones. The capacity and cost policies are one flag away, and the README shows why a bank would pick one of them.
- The analysts are simulated. Their mistakes are random and independent, while real analysts make correlated mistakes (a convincing fraud fools everyone) and get tired. The cost policy counts a missed fraud as its dollar amount, which undervalues card-testing charges of a few dollars that usually come before a large fraud.
- The feedback model is an offline experiment, not the live ranking. It beats the forest here partly because the test months contain the same five patterns analysts already labelled.
- The supervised IEEE-CIS model is an offline experiment: it is not in the API or the explorer, because its best inputs (Vesta's anonymised columns) have no equivalent in FinSight's synthetic schema. It also needs labels, which in a real bank arrive weeks late through chargebacks.
- The model is trained once on a fixed window. Monitoring now measures drift and a backtest shows what monthly retraining would give, but retraining is not scheduled automatically.
- Live scoring reads the customer's history from PostgreSQL on every call (about 35 ms of the 59). A production system would keep running per-customer aggregates in a fast store instead of recomputing them. Two purchases by one customer in the same second are ordered by id in batch but not live, a rare edge case the parity test skips.
- The model file is saved with joblib (pickle), and the API loads it for live scoring. Only use model files you created yourself.
- All amounts are in CAD, including foreign purchases (treated as already converted). Timestamps are naive local times with no time zones.
- Customers are independent: there are no shared cards, households or fraud rings.
- Loading uses pandas `to_sql` (about 30 seconds for the default dataset). PostgreSQL `COPY` would be much faster for larger datasets.
- Search is substring matching, not fuzzy or full-text search, so a typo such as "cofee" finds nothing. Searches of one or two characters can't use the trigram index and take about 100 ms.
- CSV export is capped at 50,000 rows and built in memory. The `X-Truncated` header says when the cap was hit.
- There is no authentication. Anyone who can reach the API can read every synthetic transaction and record or delete verdicts; the reviewer name is whatever the client sends. A real deployment would put sign-in in front of the API and take the reviewer from it.

## Architecture

```
┌────────────────────┐   /api/*    ┌─────────────────────┐   SQL   ┌──────────────┐
│ React + TS (Vite)  │ ──────────▶ │ FastAPI + Pydantic  │ ──────▶ │ PostgreSQL   │
│ frontend/          │   JSON      │ backend/app/        │         │ 16           │
└────────────────────┘             └─────────────────────┘         └──────────────┘
                                             ▲                            ▲    │
                                             │ loads                      │    │ reads transactions
                                  ┌─────────────────────────┐   scores   ┌┴────▼──────────────┐
                                  │ Synthetic generator     │            │ Anomaly pipeline   │
                                  │ backend/app/synthetic/  │──▶ CSV     │ backend/app/ml/    │──▶ model file,
                                  └─────────────────────────┘            └────────────────────┘    evaluation report
```

```
backend/
  app/
    main.py              FastAPI app factory, CORS, routers
    config.py            settings from environment variables
    db.py                SQLAlchemy engine, session dependency
    models.py            tables: customers, merchants, transactions, anomaly_labels,
                         model_runs, anomaly_scores, alert_reviews, monitoring_reports
    schemas.py           Pydantic request and response models
    reporting.py         reporting centre: weekly stats, missed-fraud estimate, Markdown briefing
    bootstrap.py         one command from empty database to working app (used by docker compose)
    migrations/          Alembic environment and revisions (0001 baseline, 0002 reviews, 0003 monitoring)
    api/
      health.py          liveness and database check
      filters.py         shared filter/sort parameters and validation
      transactions.py    list, facets, export, detail, anomaly detail and summary endpoints
      model.py           active model, evaluation summary, lab aggregates, monitoring report
      reviews.py         record and undo analyst verdicts
      reports.py         reporting centre and weekly briefing
      scoring.py         real-time scoring and merchant lookup
    ml/
      features.py        causal per-customer behavioural features
      evaluate.py        time-based split, PR-AUC/precision/recall, per-type and per-event recall
      baseline.py        rule-based baseline
      model.py           Isolation Forest wrapper (fit, score, percentile, save/load)
      explain.py         per-feature contributions (Shapley values) and their sanity check
      train.py           selection, threshold, evaluation and scoring in one pipeline
      store.py           read training data, write runs and scores
      report.py          Markdown evaluation report
      ieee_cis.py        external validation on the IEEE-CIS fraud dataset (local data only)
      ieee_supervised.py supervised fraud model on IEEE-CIS, with the Isolation Forest as an input
      threshold.py       capacity and cost threshold policies, operating curves
      review_sim.py      simulated analyst team (capacity, mistakes, random audits)
      feedback.py        supervised models trained on verdicts, compared with the forest
      monitor.py         PSI drift, rolling backtest, stress tests
      realtime.py        score one payment with the training feature code; latency benchmark
      cli.py             command-line entry point
    synthetic/
      catalog.py         personas, categories, cities, fictional merchants
      generator.py       normal behaviour + budget calibration
      anomalies.py       labelled anomaly injection
      io.py              CSV export and database loading
      cli.py             command-line entry point
  tests/                 pytest suite (generator, IO, API, ML pipeline, migrations, reviews, monitoring, scoring)
  Dockerfile             image for the API and the seed job
frontend/
  src/
    pages/               Overview, Transactions, Alerts, Model lab and Reports pages
    components/          filter bar, tables, drawer, anomaly panel, model card, threshold tool,
                         feedback, monitoring and live-scoring panels, Plotly wrapper
    lib/                 typed API client, filter/URL state, hash router, formatting, theme,
                         threshold and report helpers
  e2e/                   Playwright browser tests against the running stack
  Dockerfile, nginx.conf React build served by nginx, /api forwarded to the API
docker-compose.yml       the whole stack: db, seed, api, web
docs/feedback-loop.md    generated report: supervised models trained on analyst verdicts
docs/monitoring.md       generated report: drift, backtest and stress tests
docs/model-evaluation.md generated evaluation report for the current model
docs/ieee-cis-validation.md      generated report for the IEEE-CIS external validation
docs/ieee-cis-supervised.md      generated report for the supervised IEEE-CIS model
docs/external-validation.md      what the IEEE-CIS results mean, and their caveats
.github/workflows/ci.yml backend tests, Postgres load, training and alembic check; frontend tests and build;
                         the Docker stack with Playwright
```

## Getting started

**Everything, one command** (needs only Docker):

```bash
docker compose up --build    # first start takes about 2.5 minutes; then open http://localhost:8080
```

The `seed` job migrates the database, loads the synthetic data, trains the model, simulates analyst verdicts and runs the feedback and monitoring reports. It skips every step that is already done, so later starts take seconds. `SEED_CUSTOMERS=150 docker compose up --build` makes a smaller dataset. The API is also on `http://localhost:8000/docs`.

**For development** (hot reload): Python 3.11+, Node 20+, and Docker or any PostgreSQL 16 server.

```bash
# 1. Database
docker compose up -d db

# 2. Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env    # defaults already match docker compose
python -m app.synthetic.cli --load-db --csv ../data/synthetic
python -m app.ml.cli --report ../docs/model-evaluation.md   # train, evaluate, store scores (~50 s)
python -m app.ml.review_sim                                 # simulated analyst verdicts (optional)
python -m app.ml.feedback --report ../docs/feedback-loop.md # learn from verdicts (optional)
python -m app.ml.monitor --report ../docs/monitoring.md     # drift, backtest, stress tests (optional)
uvicorn app.main:app --reload    # http://localhost:8000/docs

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev    # http://localhost:5173
```

Or run `python -m app.bootstrap` instead of the five `python -m` lines. `DATABASE_URL` defaults to `postgresql+psycopg://finsight:finsight@localhost:5432/finsight` and `MODEL_PATH` to `artifacts/anomaly_model.joblib`. Every command migrates the schema first; `alembic upgrade head` (from `backend/`) does it on its own.

### Generator options

```bash
python -m app.synthetic.cli --help
python -m app.synthetic.cli --customers 1000 --start 2025-07-01 --end 2026-06-30 \
    --seed 7 --anomaly-rate 0.01 --csv ../data/synthetic --load-db
```

`--load-db` drops and recreates the FinSight tables (scores included), so running it twice does not duplicate data. Run `python -m app.ml.cli` again afterwards to score the new dataset. With the defaults (500 customers, Jan to Jun 2026, seed 42) you get about 119,000 transactions, 1% of them labelled anomalous.

### Tests

```bash
cd backend && pytest          # 180 tests: generator, IO, API, ML pipeline, migrations, reviews, thresholds, feedback, monitoring, scoring
cd frontend && npm test       # 65 tests: filter/URL state, routing, formatting, API client, themes, threshold and report helpers
cd frontend && npm run build  # type check + production build
docker compose up --build --wait && cd frontend && npx playwright install chromium && npm run e2e   # 9 browser tests
```

The backend tests use in-memory SQLite so they run without a database server. CI also loads a dataset into a real PostgreSQL service, trains the model, runs `alembic check`, and runs the browser tests against the Docker stack.

## API

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Service status and a database round-trip check |
| GET | `/api/summary` | Counts, date range, debit/credit totals, spend by category |
| GET | `/api/transactions` | Filtered, sorted, paginated list with match count and debit/credit totals |
| GET | `/api/transactions/facets` | Values for the filter controls: categories, channels, countries, date and amount bounds |
| GET | `/api/transactions/export.csv` | Same filters and sort as the list, as a CSV download (up to 50,000 rows) |
| GET | `/api/transactions/{id}` | One transaction, 404 if missing |
| GET | `/api/transactions/{id}/anomaly` | The active model's score, percentile, flag, threshold, feature values and, for the top 5% of scores, each feature's contribution to the score (`scored: false` with a reason for credits or before training) |
| GET | `/api/daily` | Daily debit series: spend, purchase count, flagged count and mean anomaly score per day (mean score is null before training); `exclude` leaves out categories, repeatable |
| GET | `/api/alerts` | Flagged transactions with their top three reasons and verdict. `status=open` (default, highest score first), `reviewed` (latest verdict first) or `all`; accepts the list's filters, `limit` 1 to 200, `offset`. `counts` gives open and reviewed totals |
| PUT | `/api/alerts/{id}/review` | Record or replace a verdict: `{"verdict": "fraud" \| "legitimate", "note"?, "reviewer"?}`. 409 for unscored rows |
| DELETE | `/api/alerts/{id}/review` | Undo a verdict (the alert reopens) |
| GET | `/api/reports/summary` | Reporting centre: totals, weekly series, confirmed precision, missed-fraud estimate from audits, breakdowns by reason, category and merchant |
| GET | `/api/reports/briefing.md` | One-page Markdown briefing for a week (`week=YYYY-MM-DD`, a Monday; default the latest) |
| POST | `/api/score` | Score one new payment live with reasons and latency; nothing stored. 404 for an unknown customer or merchant, 503 without a usable model file |
| GET | `/api/merchants` | Merchant lookup for the scoring form (`q`, `limit`) |
| GET | `/api/monitoring` | Latest drift, backtest and stress-test report for the active model (404 before `python -m app.ml.monitor`) |
| GET | `/api/lab` | Model lab aggregates: mean Shapley impact per feature over the active run's alerts, and the IEEE-CIS summary (no per-transaction data) |
| GET | `/api/model` | The active model: settings, data split, flagged count, validation/test metrics, threshold policies, operating curves and the feedback summary (404 before training) |

Interactive docs are at `http://localhost:8000/docs`.

**Transaction query parameters** (shared by the list and the export):

| Parameter | Meaning |
| --- | --- |
| `q` | Case-insensitive "contains" search over merchant name, transaction ID, account ID and city (max 64 chars; `%` and `_` match literally) |
| `category` | Repeat for several: `?category=dining&category=coffee` |
| `customer_id`, `merchant_id` | Exact account or merchant |
| `direction` | `debit` or `credit` |
| `channel` | `online`, `in_store`, `pre_authorized` or `transfer` |
| `country` | Two-letter code |
| `start`, `end` | Timestamp range, start inclusive and end exclusive |
| `min_amount`, `max_amount` | Amount range, inclusive |
| `flagged` | `true`: only transactions the model flagged; `false`: scored and not flagged |
| `sort`, `order` | `timestamp` (default), `amount`, `merchant_name`, `category`, `customer_id` or `anomaly_score`; `asc` or `desc` (default). Unscored rows sort last |
| `limit`, `offset` | Page size (1 to 500, default 50) and start row (list only) |

Every transaction in a list, detail or export also carries `anomaly_score` and `flagged` (both `null` for credits). Invalid combinations (end before start, max below min, an unknown sort field) return `422` with a message.

## Transaction explorer

The **Transactions** page (`#/transactions`) is built for working through a large table quickly:

- Search box with a 300 ms debounce, so typing "coffee" sends one request, not six. Press `/` to focus it.
- Category chips (pick several), date range, direction, channel, country, amount range and account filters. Active filters show as removable pills.
- Sortable columns, page sizes of 25 to 200, and a running match count with total spent and received for *all* matches, not just the visible page.
- Click or press Enter on a row for a detail drawer, with one-click drill-downs to everything for that account or merchant.
- **Export CSV** downloads exactly what is filtered.
- Filters live in the URL (`#/transactions?category=travel&sort=amount`), so views can be bookmarked and shared, and the back button undoes a filter change.
- A **Risk** column shows the model's score; flagged rows get a red edge. **Flagged only** (or the overview's "Review flagged" button) lists just the alerts, highest score first.
- The drawer's **Anomaly assessment** panel shows the score against the alert threshold, how it ranks among training purchases, and the feature values the model saw, translated back into plain language ("24× usual", "first purchase in this country").

### Design decisions

- **One filter definition for two endpoints.** `api/filters.py` turns query parameters into a validated `TransactionQuery`, which both the list and the CSV export use as a FastAPI dependency. The export can't drift out of sync with what the table shows.
- **Stable paging.** Every sort adds `transaction_id` as a tiebreaker. Without it, rows with equal values (many coffees cost exactly $5.80) could appear on two pages or none, because SQL doesn't guarantee an order for ties. A test pages through a whole category and checks that no row repeats or goes missing.
- **Trigram indexes for search.** A "contains" search (`ILIKE '%text%'`) can't use a normal B-tree index, so it scanned all 119k rows (about 250 ms per request). PostgreSQL's built-in `pg_trgm` extension indexes three-letter fragments, which brings a typical search down to about 5 to 15 ms. The loader also runs `VACUUM ANALYZE` after inserting. Without it, the planner saw the indexes' unmerged "pending list" from the bulk insert, priced them as expensive and kept scanning the table.
- **Offset pagination.** Simple, and lets users jump to the last page. Its cost grows with the offset because the database still walks the skipped rows. At this size the last page loads in about 50 ms. With millions of rows, keyset ("seek") pagination would be the fix.
- **Stale responses can't win.** Each new request aborts the previous one (`AbortController`), so a slow response for an old filter never replaces a newer result. The old rows stay visible, dimmed, while the next page loads.
- **No labels in the API.** Responses use an explicit Pydantic schema (`TransactionOut`). Tests check that no list, detail or export response contains anything beyond those fields, including for transactions that are labelled anomalous.
- **No router or data-grid dependency.** Routing is a 40-line hash router and the table is plain React. Two pages don't justify a router library or a data-grid package.

## Interface details

![Quant-style daily spend chart](docs/images/quant.png)

**The spend chart.** `/api/daily` returns one row per day (spend, purchases, alerts, mean score) and the Overview draws it the way a trading terminal draws a price: day-to-day spend as a line with a 20-day moving average and a shaded normal range (a ±2σ band on log spend), with the model's alerts per day underneath. A toggle switches to weekly candles. Housing is left out through `?exclude=housing`, because rent lands on the 1st and is about 20 times a normal day, which flattened everything else; the chart says so. The band is computed on log spend, since spend moves in percentages. Plotly is loaded in its own chunk, only when the chart first renders. The indicators live in `frontend/src/lib/quant.ts` and are unit-tested.

**Design.** Two themes with the same roles. Light uses the RBC palette, made for the RBC Embark application: RBC blue (`#005DAA`) for the system's own state (links, selection, the live model, the primary chart series), a deep navy sidebar, and RBC yellow (`#FFD200`) only as a small highlight, never as a data colour. FinSight borrows the colours only, not RBC's name or logo. Risk (alerts, flagged rows, alert bars) is a muted ochre rather than a loud red, and amber marks values the explanation panel calls unusual. There are no gradients on surfaces, glows, pulsing dots or count-up numbers.

**Layout.** Each page has one lead panel, and the rest is arranged around it. On the Overview that is the spend chart, with the alerts that still need a verdict beside it (click one for the model's reasons). Supporting sections such as the transaction tape and spending by category sit directly on the page under a rule, and dataset totals are one line beside the title. Shape follows role: 10px corners on lead panels, 6px on cards, 4px on controls, 2px on data marks, pills only for status and filters; only things that float (the drawer, dropdowns) have a shadow. The explorer keeps less common filters behind "More filters", and the model lab splits into tabs. F1 to F5 switch pages. Icons are [Lucide](https://lucide.dev), imported one by one so only the ones used are shipped. Hover, focus and pressed states mark what can be clicked, and all motion is off when the operating system asks for reduced motion.

**Dark mode.** The button at the bottom of the sidebar (top right on a phone) switches themes; light is the default and the choice is remembered. Dark is its own palette on near-black navy with charcoal cards, not an inversion: data colours are lighter, solid buttons use a deeper blue so white text stays readable, and raised surfaces get lighter. The theme is one attribute on `<html>` that swaps the CSS variables. Plotly can't read CSS variables, so `useChartColors` in `frontend/src/lib/theme.ts` reads them for it, and the charts have no second palette to keep in step. A small inline script sets the theme before the first paint, so a reload doesn't flash white. Emerald was tried as the dark accent and dropped: next to the ochre risk colour it is hard to tell apart with red-green colour blindness, while blue and ochre stay distinct. Unit tests check that dark defines every colour light does and that text in both themes meets WCAG AA contrast (4.5:1).

![Overview in dark mode](docs/images/overview-dark.png)

**Type.** FF Meta when the viewer has it installed. FF Meta is a commercial font, so it isn't bundled; the app ships Fira Sans instead, Meta's open-licensed sibling by the same designer (Erik Spiekermann, SIL Open Font License), so it looks close to Meta everywhere. Figures are lining throughout, tabular where numbers line up in columns (tables, bars, the tape) and proportional for big standalone numbers; JetBrains Mono only for scores and IDs. Both fonts are self-hosted through `@fontsource` (font files only, no JavaScript), so there's no call to a font CDN.

**Model lab (F4).** One page for every AI piece in the project. The Threshold, Feedback, Monitoring and Live scoring tabs are described [above](#running-it-like-a-fraud-team); the rest is below. On the Summary tab, the pipeline map shows how data flows from the two datasets through the behavioural features into the four models, the Shapley explainer, the alert threshold and evaluation; hovering traces a component's path and clicking shows what it does, its test numbers and its main limitation. Below it are a test PR-AUC leaderboard for the synthetic data and IEEE-CIS (with the random-ranking line) and the confusion matrix at the alert threshold. The Diagnostics tab shows which features drive alerts (mean absolute Shapley contribution, and how often each is the top reason), recall for each fraud pattern by model, what each IEEE-CIS feature group adds, the validation tuning grid and the spread over five seeds.

It is read-only and shows aggregates only. `/api/lab` is a single GET that sums stored Shapley values over the active run's alerts; it returns no transaction, customer or label. The IEEE-CIS numbers come from `backend/app/ml/data/ieee_cis_summary.json`, a few dozen aggregate figures copied from the two generated reports (the Kaggle data itself is never committed), and a test checks every one of them against those reports so they can't drift.

**Why a replay and not "live" data?** The data is synthetic and stored, so nothing is happening in real time. The tape plays 500 stored purchases in time order, starting two hours before the latest alert so a flagged burst shows up in the flow, and it says "replay" on screen. All motion respects the operating system's reduced-motion setting, which also starts the tape paused.

## Feature status

| Feature | Status |
| --- | --- |
| Synthetic transaction generator (personas, recurring bills, travel, labelled anomalies) | ✅ Done |
| PostgreSQL schema and loader, CSV export | ✅ Done |
| FastAPI: health, dataset summary, filtered/paginated transactions | ✅ Done |
| React overview dashboard (live data from the API) | ✅ Done |
| Transaction explorer: search, filters, sorting, pagination, detail drawer, CSV export | ✅ Done |
| Behavioural feature pipeline (15 causal, per-customer features) | ✅ Done |
| Isolation Forest anomaly model, time-based evaluation, rule-based baseline | ✅ Done |
| Scores in the API and explorer: risk column, "flagged only" filter, sort by score, detail panel | ✅ Done |
| Per-transaction explanations (Shapley values), alert queue with top reasons, "why this score" waterfall | ✅ Done |
| Light interface in the RBC palette (blue, navy, yellow highlight), a muted ochre for risk, no decorative motion, model status in the sidebar, F1 to F5 page keys | ✅ Done |
| Transaction tape: an animated replay of the stored synthetic purchases (labelled as a replay, with pause and 1×/2×/4× speed) | ✅ Done |
| Quant-style daily chart (Plotly): day-to-day spend with a 20-day moving average, ±2σ band, weekly candles and alerts per day | ✅ Done |
| Model lab: an interactive map of every AI component (data, features, Isolation Forest, baselines, supervised IEEE-CIS model, Shapley explainer, threshold, evaluation) with leaderboard, confusion matrix, feature impact, recall by fraud pattern, ablations and tuning | ✅ Done |
| Analyst verdicts on alerts (confirm, dismiss, undo) and a simulated analyst team with mistakes and random audits | ✅ Done |
| Reports page: weekly verdict statistics, confirmed precision, missed-fraud estimate from audits, downloadable weekly briefing | ✅ Done |
| Threshold policies (F1, analyst capacity, cost) with operating curves and an interactive Threshold tab | ✅ Done |
| Feedback loop: supervised models trained on verdicts, with the selection-bias learning curve | ✅ Done |
| Monitoring: PSI drift by month, rolling backtest, stress tests | ✅ Done |
| Real-time scoring endpoint and Live scoring tab | ✅ Done |
| Alembic migrations, one-command Docker stack, Playwright browser tests in CI | ✅ Done |

## Roadmap

1. ✅ Project skeleton and synthetic dataset
2. ✅ Transaction explorer: search, filters, sorting, customer and merchant drill-down, CSV export
3. ✅ Anomaly detection: causal behavioural features, Isolation Forest, time-based evaluation against labels, comparison with baselines, scores in the API and explorer, external validation on IEEE-CIS real fraud labels, and a supervised model on IEEE-CIS (PR-AUC 0.51) with the forest as an input
4. ✅ Explanations: Shapley contributions for every alert, alert queue, "why this score" panel, trading-terminal restyle. The amount-spike fixes tried were all worse overall and are documented, not shipped
5. ✅ Running it like a fraud team: analyst verdicts, reporting centre, capacity and cost thresholds, a feedback loop, monitoring, real-time scoring, Alembic, Docker and browser tests
6. Next: deploy a public demo; schedule retraining and monitoring; sign-in so verdicts carry a real reviewer; a short write-up of the research as a paper
