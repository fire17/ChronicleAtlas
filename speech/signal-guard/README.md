# Speaker profile input check

The phone and the CI runner share [VoiceSupport.kt](src/VoiceSupport.kt). The app should compile only the `src/` directory. Other Kotlin files in this directory implement diagnostics and unselected experiments.

For an eligible, unmasked single-speaker observation, concatenate only the chosen clean speech regions and cap the result at 8 s. Use 16 kHz mono float samples at their decoded scale. Inside the worker, before computing an embedding, apply the veto.

```kotlin
if (!sufficientVoice(voiced)) continue
index.assign(vector(voiced), identities.values.toSet())?.let { identities[key] = it }
```

The loop in this example is the per-speaker assignment loop. Never skip the transcript or skip recording because the check returned false. Preserve the activity, overlap flags, original evidence and an unknown attribution. Keep all existing duration, margin and overlap rules. An accepted region can still be a mixture, background noise or a different speaker. This is a conservative check on profile inputs.

The initial test rejected every deliberately padded and severe noise input while preserving all tested clear 1–3 s observations. A further independent check lost one correct link in 26 on one-second crops. Real whispered windows were retained in the available one-reader corpus. Two moving filtered-noise controls still yielded high impostor scores. The research-only variation rule rejected much of the fan-noise speech and must stay out of production. Further trials appear in [the research log](../RESEARCH.md).
