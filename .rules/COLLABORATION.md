# Shared-agent work

Delegate only when authorized by the user or applicable instructions. At most eight
delegations per plan. Delegate a bounded deliverable, not another planning exercise.
Each prompt includes role, relevant code/context, complete errors if relevant,
deliverable, exclusions, constraints and an exact verification command.

For an explicitly assigned parallel campaign, use one OPEN increment per assigned
plan. Record each owner and scope in the campaign's plan, not in these rules. One
coordinator owns ONGOING/currentResearch; each agent owns its findings STATE and
INCREMENTS. Do not edit shared profiles, source, corpus or builds underneath peers.
Offer shared-code patches for coordination; completed independent findings can
state required-but-unbuilt integration without claiming the tool is integrated.

All checkouts use the same absolute lease:
`/home/methos/Documents/faculdade/TCC_bug_amd/build/research-campaign.gpu.lock`.
Use `flock -n -E 75` around the supported tcc operation, or the in-process lease that
`tcc bench canary` holds through `core.gpuclock`. Exit 75 means busy; do
independent work and wait at most 60 seconds per call. Never delete/bypass the lock.
Timing holds the lease for the whole interval in METHODOLOGY, not per child run.
CPU-heavy builds/stress tests also wait during protected timing.

Separate session/experiment/artifact IDs, and preserve source/input hashes before
another agent can edit them. One coordinator manages the index when authorized;
never stage peers' or unrelated changes. A previous campaign's commit permission
is not general permission for a new review.

An assigned multi-increment task continues through its acceptance criteria.
A recorded failed gate can finish a bounded diagnosis, but cannot waive required
execution or convert an external blocker to a measured null. Finish independent
checks, document the blocker and remaining criteria, and respect actual goal-tool
status rules. Stored launch prompts do not create fresh authorization or goals.

Coordinator review checks raw artifacts, source versions, math, gates, test content
and tool interfaces. Promote each claim/tool separately; never equate a report's
COMPLETE label or passing fixture tests with scientific validation.
