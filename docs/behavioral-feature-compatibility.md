# Behavioral feature compatibility

## Existing training-side variables

The supplied HBN field documentation names `NIH7_Flanker`, `NIH7_Flanker_P`, `NIH7_Card`, and `NIH7_Card_P`. These are standardized task summary scores and percentiles. The frozen inference adapter and ordered feature contract govern the original-source path. The two fitted cognitive classifiers use five SAAT features and, for the combined classifier, two original NIH score values. NIH percentiles do not replace the original scores.

## AttenDx measurements

The legacy two-task protocol stores raw scored trial events and derives custom task measurements under the versioned `attendx_flanker_*` and `attendx_dccs_*` prefixes. Participant-facing names are Focus and Rule Shift. Measures include accuracy, condition accuracy, response-time summaries, condition differences, omissions, perseverative errors, event counts, and quality flags. They remain attached to the participant assessment session.

## Compatibility status

| Training-side representation | AttenDx representation | Mapping status |
| --- | --- | --- |
| `NIH7_Flanker` | Focus trial accuracy and reaction-time measures | Related construct; not score-equivalent |
| `NIH7_Flanker_P` | Focus trial accuracy and reaction-time measures | No validated percentile mapping |
| `NIH7_Card` | Rule Shift trial accuracy and transition measures | Related construct; not score-equivalent |
| `NIH7_Card_P` | Rule Shift trial accuracy and transition measures | No validated percentile mapping |

No exact mapping is validated. Custom accuracy, reaction time, interference, switch-cost, or perseverative-error measures must not be converted to NIH Toolbox scores or percentiles. These legacy measurements do not satisfy the original-source model contract.

## Current deployment

The current [AttenDx Focus protocol](attendx-focus.md) reports descriptive browser results. The private multimodal deployment supports explicitly labeled experimental proxies for eligible demonstration runs. This is not a validated conversion to HBN measurements or NIH scores. Verified original-source inputs follow the signed import or eligible History workflow described in [multimodal intake](multimodal-workspace.md). The original research evaluation does not establish performance for browser proxies.
