# Round 6 results

Protocol: reports/research/round6_protocol.md

## A. CIB GDR premium after the EGX close -> next EGX day

GDR data: 2013-02-04 .. 2026-12-11 (3500 days). Strong = |S| > 0.0382.

| target | period | days | corr | strong days | strong accuracy |
|---|---|---|---|---|---|
| COMI | dev | 1444 | +0.106 | 289 | **54.7%** |
| COMI | test | 1189 | +0.051 | 410 | **53.7%** |
| EGX30 | dev | 1444 | +0.123 | 289 | **57.4%** |
| EGX30 | test | 1189 | -0.013 | 410 | **51.2%** |
| EW50 | dev | 1444 | +0.095 | 289 | **55.0%** |
| EW50 | test | 1189 | -0.055 | 410 | **46.6%** |

**A verdict: nothing passed**

## B. Rolling calibration of the 10-90% range (target 80%)

| test | H | raw inside | calibrated inside | raw median width | calibrated median width |
|---|---|---|---|---|---|
| B 2022-26 | 5 | 73.4% | **79.3%** | 12.9 pts | 15.3 pts |
| A 2022-26 | 5 | 73.8% | **79.5%** | 12.8 pts | 14.9 pts |
| B 2022-26 | 10 | 72.5% | **79.1%** | 18.1 pts | 21.5 pts |
| A 2022-26 | 10 | 73.1% | **79.1%** | 17.9 pts | 21.2 pts |
| B 2022-26 | 20 | 72.5% | **79.4%** | 25.6 pts | 30.9 pts |
| A 2022-26 | 20 | 71.8% | **78.5%** | 25.4 pts | 29.9 pts |

**B verdict: PASS**

## C. Egypt calendar (EW50 daily return)

| day type | period | days | mean | others mean | t | mean abs ratio |
|---|---|---|---|---|---|---|
| Ramadan | dev | 121 | -0.210% | +0.046% | -1.67 | 1.10 |
| Ramadan | test | 98 | +0.094% | +0.122% | -0.14 | 1.31 |
| pre-holiday | dev | 49 | +0.296% | +0.016% | +2.03 | 0.68 |
| pre-holiday | test | 49 | +0.583% | +0.100% | +2.80 | 0.84 |
| post-holiday | dev | 49 | +0.545% | +0.007% | +1.90 | 1.28 |
| post-holiday | test | 49 | +0.298% | +0.112% | +0.74 | 1.11 |
| turn of month | dev | 288 | +0.016% | +0.027% | -0.12 | 0.91 |
| turn of month | test | 239 | +0.253% | +0.086% | +1.39 | 1.06 |

**C verdict: PASS for pre-holiday: return, pre-holiday: volatility**
