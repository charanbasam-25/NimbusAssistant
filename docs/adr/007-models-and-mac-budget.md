# ADR 007 · Models and Mac resource budget

Date: 2026-12-18
Status: Accepted for the v2 design

## Decision

Use local Ollama generation by default. Start development with quantized
Qwen2.5 7B and use Llama 3.2 3B for smoke tests. Keep BGE-M3 through Ollama
for embeddings, as in v1. Record the installed model tag and digest with
results. Evaluate Qwen3 8B as an alternative only if needed, with the same
cases and a recorded substitution.

Plan against the build machine's 16 GB RAM and 256 GB disk. The kit estimates
14–16 GB used with generation, embedding, and Docker running together.
Keep at least 40 GB of disk free, limit Docker storage, and run long local
jobs on power. Verify actual memory, disk use, latency, and model availability
during setup.

Use fakes and recorded trajectories in unit tests. Iterate on quick local
subsets. Use the plan's 40-question subset to compare local and hosted runs.
Hosted milestone runs are optional and require approval with the estimated
call count and cost. Pin any approved hosted model snapshot, keep credentials
in the local environment, and report token use, costs, and any model-family
overlap between generation and judging. Keep the frozen v4 judge as the
comparison reference and retain expert or owner labels as independent evidence.

## Verification planned

Verify the local smoke profile and embedder in M1.1. Measure the configured
profiles on the same cases and record the machine and model IDs in the
milestone report.

[Stack and hardware plan](../v2-plan.md#6-stack-on-the-mac-m2-air-16-gb-256-gb)
