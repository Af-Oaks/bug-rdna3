# Repository instructions

Read [.rules/README.md](.rules/README.md), then [.rules/PROJECT.md](.rules/PROJECT.md).
These are the shared rules for all agents and humans in this repository.

Before research work, read the relevant workflow, methodology and metrics there;
start from [ONGOING.md](ONGOING.md) and [currentResearch](docs/currentResearch.md).
Use the repository-local shared skills when applicable: they live in `.rules/skills/`
and are exposed unchanged through `.agents/skills/` and `.claude/skills/`. A skill names
the code that does the work; the code, not the skill text, is what gets audited.

Current user instructions and execution permissions take precedence. Preserve
unrelated work and archive original documents with a manifest. Run repository
lint before finishing. Keep all substantive project rules in `.rules/` (1,500-line
maximum), not in duplicate model-specific instruction files.
