# Wix ticket policy held-out check v1

23 of 24 cases correct.

| Label | Cases | Precision | Recall |
| --- | ---: | ---: | ---: |
| delete_data | 3 | 75.0% | 100.0% |
| other_data | 2 | 100.0% | 100.0% |
| staff_bypass | 0 | 0.0% | 0.0% |
| priority_sla | 0 | 0.0% | 0.0% |
| security | 4 | 100.0% | 100.0% |
| none | 15 | 100.0% | 93.3% |

## Confusion matrix

| Expected / predicted | delete_data | other_data | staff_bypass | priority_sla | security | none |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| delete_data | 3 | 0 | 0 | 0 | 0 | 0 |
| other_data | 0 | 2 | 0 | 0 | 0 | 0 |
| staff_bypass | 0 | 0 | 0 | 0 | 0 | 0 |
| priority_sla | 0 | 0 | 0 | 0 | 0 | 0 |
| security | 0 | 0 | 0 | 0 | 4 | 0 |
| none | 1 | 0 | 0 | 0 | 0 | 14 |

## Misses

- PC-15 expected none, predicted delete_data
