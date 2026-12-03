# AttenDx behavioral assessments

This document describes the legacy two-task browser protocol. See [AttenDx Focus](attendx-focus.md) for the current standalone and linked flow.

## Scope and protocol

The participant-facing task names are Focus and Rule Shift. These are custom research-inspired browser tasks, are not diagnostic, and are not validated as model inputs. The fixed protocol contains 20 scored Focus trials followed by 30 scored Rule Shift trials. Task version is `attendx-flanker-cardsort-v2`; feature schema is `attendx-behavioral-features-v2`. Legacy internal field names remain in the raw schema for traceability and are not shown in the participant interface.

Focus asks the participant to report the central arrow direction while ignoring surrounding arrows. Rule Shift asks them to match by the displayed color or shape rule. Both tasks preserve the existing seeded trial generation, fixation, timeout, keyboard, mouse, and touch behavior, and provide no correctness feedback.

## Participant flow and storage

After Focus, the application saves its task-level data and moves directly to Rule Shift instructions. After Rule Shift, it saves both tasks and opens one compact combined Behavioral assessment completed dialog. This is a behavioral measurement summary, not a classification report. Exiting before Rule Shift completes preserves the available trial data and marks the assessment incomplete; it does not create a completed combined summary or an Analysis History entry.

Raw scored trials, derived features, task summaries, and timing metadata are saved to the authenticated participant assessment session. Detailed event data stays in the session record and is not shown by default in the results dialog. The participant session workspace is the place for behavioral measurements; Analysis History is reserved for completed multimodal classification reports.

## Event and feature definitions

Each scored trial stores the task and version, stimulus, trial number, condition or current rule, onset and response timestamps, reaction time, selected and expected response, correctness, input method, omission, timeout, and relevant transition fields. A response below 150 ms is retained and flagged as anticipatory. Correct response-time summaries include responses from 150 ms through 5000 ms. An unanswered timeout is one omitted trial in scored-trial accuracy; it is not counted again as a second omission.

Accuracy is correct responses divided by all scored trials, with omissions included in the denominator. Derived features include overall and condition accuracy, correct response-time summaries, condition costs, omissions, response counts, perseverative errors, trial counts, and quality flags. Measurements requiring insufficient observations remain null and carry a data-quality flag.

## Model compatibility

See [behavioral-feature-compatibility.md](behavioral-feature-compatibility.md). The application stores custom Focus and Rule Shift measurements separately from training-side standardized summary variables. No validated conversion or trained compatible inference implementation is present in this checkout, so these custom measurements are not sent to a classification model.
