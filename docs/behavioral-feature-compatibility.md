# Behavioral feature compatibility

## Existing training-side variables

The supplied HBN field documentation names `NIH7_Flanker`, `NIH7_Flanker_P`, `NIH7_Card`, and `NIH7_Card_P`. These are standardized task summary scores and percentiles. No model training notebook, preprocessing implementation, serialized model, or exact feature-vector builder was found in this application checkout, so the exact model input columns, ordering, transformations, percentile use, missing-value handling, and input dimensions cannot be verified here.

## AttenDx measurements

The application stores raw scored trial events and derives custom task measurements under the versioned `attendx_flanker_*` and `attendx_dccs_*` prefixes. Participant-facing names are Focus and Rule Shift. Measures include accuracy, condition accuracy, response-time summaries, condition differences, omissions, perseverative errors, event counts, and quality flags. They remain attached to the participant assessment session.

## Compatibility status

| Training-side representation | AttenDx representation | Mapping status |
| --- | --- | --- |
| `NIH7_Flanker` | Focus trial accuracy and reaction-time measures | Related construct; not score-equivalent |
| `NIH7_Flanker_P` | Focus trial accuracy and reaction-time measures | No validated percentile mapping |
| `NIH7_Card` | Rule Shift trial accuracy and transition measures | Related construct; not score-equivalent |
| `NIH7_Card_P` | Rule Shift trial accuracy and transition measures | No validated percentile mapping |

No exact mapping is validated. Custom accuracy, reaction time, interference, switch-cost, or perseverative-error measures must not be converted to NIH Toolbox scores or percentiles. The current application does not pass these custom fields to a trained model.

## Needed before integration

Inspect the actual training and preprocessing source when it is available. Record the exact source columns and order, transformations, missing-data policy, model input dimension, and model version. Any use of Focus or Rule Shift as a replacement or additional feature requires a documented compatibility study and likely a retrained model with a versioned feature schema. Until then, model compatibility remains pending and multimodal classification stays unavailable.
