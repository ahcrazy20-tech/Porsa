# Round 5B: direction accuracy (up / down) and range

Protocol: reports/research/round5_protocol.md, addendum B. Train = half A 2016-21.

## 5 trading days

| test | calls | coverage | base rate up | accuracy all calls | up calls: n / right | down calls: n / right | all days accuracy |
|---|---|---|---|---|---|---|---|
| B 2016-21 (tails 5%) | 2572 | 9.1% | 46.4% | **78.9%** | 1245 / 79.2% | 1327 / 78.6% | 61.7% |
| B 2022-26 (tails 5%) | 2898 | 10.5% | 49.7% | **48.8%** | 2556 / 49.5% | 342 / 43.6% | 49.7% |
| A 2022-26 (tails 5%) | 2876 | 9.5% | 50.4% | **47.8%** | 2578 / 48.3% | 298 / 43.3% | 49.2% |
| B 2016-21 (tails 10%) | 5304 | 18.8% | 46.4% | **74.5%** | 2659 / 72.8% | 2645 / 76.1% | 61.7% |
| B 2022-26 (tails 10%) | 4846 | 17.6% | 49.7% | **48.6%** | 3726 / 48.9% | 1120 / 47.4% | 49.7% |
| A 2022-26 (tails 10%) | 5111 | 16.9% | 50.4% | **47.3%** | 3859 / 48.6% | 1252 / 43.5% | 49.2% |

Range (10%-90% band; an honest band holds ~80% of outcomes):

| test | inside band | below | above | median width | median of real move |
|---|---|---|---|---|---|
| B 2016-21 | 79.8% | 10.1% | 10.1% | 13.1 pts | 3.4% |
| B 2022-26 | 73.4% | 13.5% | 13.1% | 12.9 pts | 3.6% |
| A 2022-26 | 73.8% | 12.7% | 13.5% | 12.8 pts | 3.5% |

## 10 trading days

| test | calls | coverage | base rate up | accuracy all calls | up calls: n / right | down calls: n / right | all days accuracy |
|---|---|---|---|---|---|---|---|
| B 2016-21 (tails 5%) | 2593 | 9.2% | 47.1% | **80.0%** | 1289 / 80.1% | 1304 / 79.9% | 62.2% |
| B 2022-26 (tails 5%) | 2683 | 9.8% | 50.7% | **53.6%** | 2145 / 54.2% | 538 / 51.1% | 50.1% |
| A 2022-26 (tails 5%) | 2746 | 9.1% | 52.0% | **51.0%** | 2194 / 52.7% | 552 / 44.2% | 49.3% |
| B 2016-21 (tails 10%) | 5401 | 19.2% | 47.1% | **76.4%** | 2751 / 75.1% | 2650 / 77.7% | 62.2% |
| B 2022-26 (tails 10%) | 4493 | 16.4% | 50.7% | **55.8%** | 3079 / 57.1% | 1414 / 52.8% | 50.1% |
| A 2022-26 (tails 10%) | 4589 | 15.2% | 52.0% | **53.0%** | 3144 / 54.4% | 1445 / 50.0% | 49.3% |

Range (10%-90% band; an honest band holds ~80% of outcomes):

| test | inside band | below | above | median width | median of real move |
|---|---|---|---|---|---|
| B 2016-21 | 80.0% | 9.8% | 10.2% | 19.4 pts | 5.1% |
| B 2022-26 | 72.5% | 13.0% | 14.5% | 18.1 pts | 5.2% |
| A 2022-26 | 73.1% | 11.6% | 15.2% | 17.9 pts | 5.1% |

## 20 trading days

| test | calls | coverage | base rate up | accuracy all calls | up calls: n / right | down calls: n / right | all days accuracy |
|---|---|---|---|---|---|---|---|
| B 2016-21 (tails 5%) | 2507 | 8.9% | 47.0% | **75.2%** | 1166 / 76.9% | 1341 / 73.7% | 61.2% |
| B 2022-26 (tails 5%) | 2512 | 9.2% | 51.8% | **54.6%** | 1906 / 52.6% | 606 / 60.9% | 50.8% |
| A 2022-26 (tails 5%) | 2588 | 8.6% | 53.2% | **50.9%** | 1907 / 50.0% | 681 / 53.6% | 48.1% |
| B 2016-21 (tails 10%) | 5148 | 18.3% | 47.0% | **72.9%** | 2402 / 73.6% | 2746 / 72.3% | 61.2% |
| B 2022-26 (tails 10%) | 4376 | 16.1% | 51.8% | **53.5%** | 2691 / 52.2% | 1685 / 55.4% | 50.8% |
| A 2022-26 (tails 10%) | 4609 | 15.4% | 53.2% | **48.5%** | 2678 / 49.1% | 1931 / 47.6% | 48.1% |

Range (10%-90% band; an honest band holds ~80% of outcomes):

| test | inside band | below | above | median width | median of real move |
|---|---|---|---|---|---|
| B 2016-21 | 80.2% | 10.2% | 9.6% | 28.9 pts | 7.4% |
| B 2022-26 | 72.5% | 10.7% | 16.8% | 25.6 pts | 7.4% |
| A 2022-26 | 71.8% | 9.7% | 18.5% | 25.4 pts | 7.2% |

## Verdict

No horizon passed: confident calls did not reach >= 70% accuracy in all three tests while beating 'always up' by 10 points.
