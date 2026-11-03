# Terminal use

Prefix shell commands with the installed `rtk`; use `rtk proxy <command>` when
exact raw output matters or RTK has no matching command. Preserve actual commands
in provenance; token filtering is not evidence validation.

Use `rg`/`rg --files` for searches. The Python runtime and tcc entry point are
`./build/venv/bin/python` and `./build/venv/bin/tcc`. GPU/corpus operations retain
the CLI, environment, provenance and lease requirements in PROJECT/METHODOLOGY.
Respect sandbox approval requirements; RTK does not change execution permissions.
