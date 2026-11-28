# AttenDx Focus protocol

AttenDx Focus now defaults to `attendx-focus-short-v2`. The original 116-trial `attendx-focus-exploratory-v1` configuration remains available internally. It provides descriptive browser measurements. Standalone use is self-administered by adults who acknowledge participation when starting. A linked attempt uses the existing participant and authorization from the multimodal analysis.

| Task | Trials | Browser schedule |
| --- | --- | --- |
| SAAT | 20 Sustained (14 targets), 20 Impulsive (6 targets) | 200 ms between windows, 650 ms visible stimulus, 1,000 ms response window from onset. A response does not advance the next stimulus. About 48 seconds. |
| Arrow Flanker | 12, equally split across congruency and direction | 500 ms fixation, up to 5,000 ms for a response, 180 ms after each trial. |
| Dimensional Change Card Sort | 12, equally split across color and shape with 5–6 rule switches | 500 ms fixation, up to 5,000 ms for a response, 180 ms after each trial. |

The 64-trial protocol is estimated at two to three minutes including instructions, depending on response speed. The response windows match the original configuration. Keyboard repeats and late responses are excluded. Pause, visibility loss and focus loss invalidate the current task block. Recovery starts that task again after the participant confirms and reads the instructions.

An aggregate audit of the locally archived HBN ACE_SAAT trial-accuracy columns found 1,327 complete Impulsive blocks with 12 targets. Of 1,327 complete Sustained blocks, 1,326 contained 28 targets and one contained 27. The checkpoint and archived training source establish the input feature construction, but do not establish presentation timing, the exact stimulus, response-time units, or verified NIH7 scoring. The local upper/lower circle, shuffled order and timing are a separate exploratory administration.

SAAT reports condition-level hits, misses, false alarms, correct rejections, descriptive d-prime and hit-time summaries. Flanker reports accuracy and correct reaction times by congruency. Card Sort reports accuracy, correct reaction times, errors and switch/repeat comparisons where available. No frozen Model 3 features are produced. `P_dprime`, `P_criterion`, `P_logrt`, `P_logrt_sd` and `P_slow` need validated SAAT administration and the training-fitted transformations. `NIH7_Flanker` and `NIH7_Card` need verified standardized results. Browser measurements and the PDF do not satisfy the model input contract.

The server saves each completed task block under the authenticated assessment. A recovered draft retains only completed blocks. Unfinished checkpoints expire after 30 days of inactivity by default (`ATTENDX_FOCUS_RETENTION_DAYS`), and expired checkpoint measurements are removed on subsequent draft access. Completed attempt events and descriptive results are saved to the authenticated assessment. The existing report renderer generates and caches the cognitive PDF for that attempt. Linked attempts remain under their existing multimodal analysis ID and do not create standalone history records. Cognitive PDF import remains unavailable for model use.
