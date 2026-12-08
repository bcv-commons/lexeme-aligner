# History

Earlier plans and measurement logs, kept as they were written. They are not updated: names, numbers, paths and "next
steps" in them describe their own date. For the current state see [../architecture.md](../architecture.md).

| File | Written | What it is |
|---|---|---|
| [aligner-plan.md](aligner-plan.md) | 2026-07 | the original proposal, before anything was built: why align to a Strong's-tagged source, the methods, the inputs |
| [bibles-recipe-layer.md](bibles-recipe-layer.md) | 2026-07 | how target texts are fetched and pinned instead of copied; the first Proskomma converter |
| [roadmap.md](roadmap.md) | 2026-07 to 2026-10 | the first roadmap: single-language pilots, the first benchmarks, the design of pooling several editions |
| [data-contracts.md](data-contracts.md) | 2026-09 | the rule that projects exchange pinned files, not code or services |
| [DATA.md](DATA.md) | 2026-09 to 2026-10 | input and output schemas of the first chain (the `align_<method>_<tag>_<BOOK>.jsonl` record is still in use) |
| [pipeline-overview.md](pipeline-overview.md) | 2026-09 | step-by-step engineering log of the whole-word chain, with the measured "protections" that code comments cite by number |
| [developer-architecture-2026-10.md](developer-architecture-2026-10.md) | 2026-10 | the developer overview before source parts; long notes on the gap-fill priors |
| [resource-map-2026-10-21.md](resource-map-2026-10-21.md) | 2026-10-21 | every outside resource, where it comes from and which module reads it, in more detail than the current page |
| [llm-experiment.md](llm-experiment.md) | 2026-10 | the first language-model experiment (`eval/llm_align.py`, `make llm-align`), five strategies and their results |
