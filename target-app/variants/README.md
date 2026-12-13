# Fault-injection scenarios for phase 4

These cases describe controlled copies of the healthy churn project. Run them
one at a time in a disposable `deployops-target` namespace after the healthy
flow has passed. Never apply an intentionally broken variant to a shared or
production cluster.

| Case | Controlled fault | Expected symptom | Recovery to verify |
|---|---|---|---|
| `missing-dep` | Remove `fastapi` from `requirements-api.txt` | API container exits with `ModuleNotFoundError` / `CrashLoopBackOff` | Diagnostic identifies the missing dependency and proposes restoring it |
| `wrong-port` | Make the app listen on 8001 while the generated Service/probes target 8000 | Readiness probe failure | Diagnostic identifies the port mismatch and proposes a consistent port |
| `low-memory` | Set a deliberately too-small memory limit in the generated Deployment | `OOMKilled` | Diagnostic identifies memory pressure and proposes a bounded increase |
| `missing-secret` | Make the app require a named environment variable from a Secret that is absent | Pod reports a missing Secret | Diagnostic identifies the absent reference without reading Secret contents |
| `bad-image` | Change the generated image reference to a nonexistent local tag | `ImagePullBackOff` | Diagnostic identifies the image reference and proposes the built tag |

## Recorded cluster runs (2026-12-13)

Two controlled failures were applied one at a time in `deployops-target`,
diagnosed with the configured Groq model, and recovered by reapplying the
healthy Deployment manifest. The existing healthy replica stayed available
during each rollout.

| Case | Observed evidence | Diagnosis | Recovery |
|---|---|---|---|
| `bad-image` | `ErrImageNeverPull` for `deployops/app:missing-variant` | `ImagePullBackOff` | Reapplied `deployops/app:latest`; rollout returned healthy |
| `bad-readiness` | readiness probe returned HTTP 404 for `/not-found` | `ReadinessProbeFailed` | Reapplied the healthy `/health` probe; rollout returned healthy |

The remaining `missing-dep`, `low-memory`, and `missing-secret` scenarios are
specified above but have not been run on the cluster.
