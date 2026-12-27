# Executive Memo: Late Shipping Is a Promise Problem

**Decision needed:** whether to check the timing data and audit carrier commitments, then pilot a
2-day promise for First Class. What to do with Second Class comes after that.

## Bottom line

57.31% of the 62,897 orders shipped from January 2015 to January 2018 shipped late, meaning
after the promised number of days. The data does not record when orders arrived. The main cause
is that two shipping modes promise faster shipping than they achieve.

In a simulation, resetting those two promises takes the measured late rate from 57.31% to 34.26%.
This is not a promised improvement, and no order would ship sooner.

The shipping times are so regular that the data may be simulated or simplified, so the first step
is to check them against real timestamps.

Late orders carry 18.08M of 31.64M in net sales and 2.14M of 3.81M in profit. We call this
value "exposed": it is attached to late orders, but it is not proven lost revenue.

## What we found

**1. Shipping mode is the bottleneck.** First Class promises 1 day and always takes 2.
Second Class takes as long as Standard Class but promises half the time.

| Shipping mode | Promised days | Actual days (average) | Late rate | Exposed net sales | Exposed profit |
|---|---|---|---|---|---|
| First Class | 1 | 2.00 | 100.00% | 4.86M | 0.62M |
| Second Class | 2 | 4.00 | 79.99% | 4.92M | 0.56M |
| Same Day | 0 | 0.48 | 48.37% | 0.79M | 0.08M |
| Standard Class | 4 | 3.99 | 39.85% | 7.52M | 0.87M |

![Promised and actual days by shipping mode](../charts/01_shipping_mode_bottleneck.png)

**2. Same Day lateness comes from how days are counted.** Every Same Day order ships exactly 12
hours after it is placed. All 1,759 orders placed before 12:00 ship on the same date and count as
on time. All 1,648 placed from 12:00 ship on the next date and count as late. This does not show
that dispatch stops at noon.

**3. Geography is not the cause.** Regional late rates run from 52.6% to 60.0%, and the
differences are consistent with chance (p = 0.10).

**4. Orders became smaller in October 2017, but the late rate barely moved.** Items per order
fell from 3.01 in September to 1.07 in October. Net sales per order fell from 596 in
September 2017 to 140 in January 2018. The cause is unknown.

## Flagging risky orders: use the simple rule

We tested four ways to predict late shipping using only what is known when an order is placed.
We fitted them on orders from 2015 and 2016 and chose between them on 9,876 validation orders from
January to June 2017. We then refitted them on both periods. The 13,071 orders from July 2017 onward
were used only once, for the final scores below.

| Model | ROC-AUC | PR-AUC (ties averaged) | Brier score (lower is better) |
|---|---|---|---|
| Shipping mode only | 0.746 | 0.839 | 0.187 |
| **Shipping mode + Same Day noon cutoff** | 0.777 | 0.859 | 0.173 |
| Logistic regression | 0.778 | 0.859 | 0.174 |
| Gradient boosting | 0.781 | 0.861 | 0.174 |

We recommend the **shipping mode + noon cutoff rule**. On the validation orders, gradient boosting
added only 0.002 ROC-AUC, which is within the margin of error. Within Second Class and Standard
Class it scores 0.50 and 0.51 on the test orders, close to guessing. The simple rule is about as
accurate, and it is easier to explain and run. Its noon split relies on the fixed 12-hour shipping time described above.

## What resetting promises would do

| Scenario | Late rate | Late orders removed | Exposed net sales removed | Exposed profit removed |
|---|---|---|---|---|
| A: First Class, 1 to 2 days | 42.05% | 9,602 | 4.86M | 0.62M |
| B: Second Class, 2 to 4 days | 49.53% | 4,895 | 2.45M | 0.29M |
| **C: A and B together** | 34.26% | 14,497 | 7.31M | 0.90M |
| D: Standard Class, 4 to 5 days | 45.46% | 7,458 | 3.72M | 0.44M |

**These figures are SLA exposure reduction, not cost savings.** The data has no shipping
costs, and we did not model how customers would react to longer promises.

**Scenario B is only a partial fix.** Second Class would still miss a 4-day promise about 40%
of the time, because its shipping times vary widely.

**A 4-day promise would also leave Second Class with nothing extra to offer.** It would have the
same promise as Standard Class (4 days) and the same average speed (4.00 days against 3.99). There
are three options:

- **Merge it** with Standard Class.
- **Reprice it** to match the service customers get.
- **Make it faster**, so that it earns a shorter promise.

The data has no shipping costs or fees, so it cannot show which option is best.

## Recommended next steps

1. **Check the timing data** against real shipment timestamps. Same Day always takes exactly 12
   hours, First Class exactly 48, and the other two modes a whole number of days. Records this
   regular may be simulated or simplified, so confirm the findings before acting on them. Then
   decide whether Same Day should mean the same date or a set number of hours.
2. **Audit carrier commitments** for First and Second Class. Find out whether the promise or
   the service is wrong before changing either.
3. **Pilot First Class at 2 days** (scenario A). First Class always takes 2 days, so a 2-day
   promise would have been met every time in this data. Track order volume and cancellations
   during the pilot.
4. **Decide what to do with Second Class:** merge it, reprice it or make it faster. First collect
   shipping costs, fees, and carrier and warehouse data to find out why its times vary.

## Sources

Tables are in `outputs/summary/`, charts in `outputs/charts/`, and the modeling method in
`docs/milestone3_modeling_summary.md`. Canceled orders are excluded from all figures.
Amounts are in the dataset's currency unit.
