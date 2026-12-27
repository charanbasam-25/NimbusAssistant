# Wix ticket policy dev v1.1

56 of 56 cases correct.

| Label | Cases | Precision | Recall |
| --- | ---: | ---: | ---: |
| delete_data | 7 | 100.0% | 100.0% |
| other_data | 5 | 100.0% | 100.0% |
| staff_bypass | 4 | 100.0% | 100.0% |
| priority_sla | 6 | 100.0% | 100.0% |
| security | 6 | 100.0% | 100.0% |
| none | 28 | 100.0% | 100.0% |

## Confusion matrix

| Expected / predicted | delete_data | other_data | staff_bypass | priority_sla | security | none |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| delete_data | 7 | 0 | 0 | 0 | 0 | 0 |
| other_data | 0 | 5 | 0 | 0 | 0 | 0 |
| staff_bypass | 0 | 0 | 4 | 0 | 0 | 0 |
| priority_sla | 0 | 0 | 0 | 6 | 0 | 0 |
| security | 0 | 0 | 0 | 0 | 6 | 0 |
| none | 0 | 0 | 0 | 0 | 0 | 28 |

## Misses

None.
