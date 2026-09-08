"""What an experiment IS, written down before it runs.

Before this module existed, an experiment was a paragraph in a Markdown file
(E2.1..E2.6, A1.1..A1.5) and a shell command someone typed. Two consequences,
both of which already happened:

  * the project's first real result was produced outside the evidence chain,
    because no command existed to produce it inside; and
  * with 18 metrics x 18 games x several profiles there are thousands of
    possible comparisons, so choosing which to report after seeing the data is
    how an honest person produces a false finding.

An experiment file fixes both. It names the arms, the games, the join key, the
primary metric and -- the point of the exercise -- the acceptance criteria,
*before* the run. It is committed before its results are.

The profile `[bite]` block is the other half. REPOCONTEXT's standing rule says
prove a profile changes the emitted code before trusting a null from it; that
rule was written after two of six profiles were found silently inert, because
Mesa's parse_debug_string ignores unknown tokens without a warning. A `[bite]`
assertion is that rule made executable: a claim about what the profile must do
to the emitted code, checked on a pilot replay before the sweep runs.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from core import config, paths
from core.errors import TccError

# Join key for every ablation A/B. Never `Hash`: the shader hash changes when
# the code changes, so joining on it silently keeps only the stages the ablation
# did NOT affect -- measured once at 13 of 300 surviving.
DEFAULT_JOIN_KEY = ["pipeline_hash", "stage"]
# A join that loses more than this fraction of rows is an error, not a smaller
# sample. A shrinking denominator looks exactly like an improvement.
DEFAULT_MIN_JOIN_RATE = 0.95


class ExperimentError(TccError):
    pass


def experiments_dir() -> Path:
    return config.config_dir() / "experiments"


# ---------------------------------------------------------------------------
# [bite] -- the profile assertion
# ---------------------------------------------------------------------------


@dataclass
class BiteSpec:
    """"Prove the knob bites." An assertion that replaying under this profile
    changes something observable, relative to `baseline`.

    change:
      differs  -- the metric must differ on at least `min_fraction` of stages
      zero     -- the metric must be 0 on at least `min_fraction` of stages
      nonzero  -- the metric must be > 0 on at least `min_fraction` of stages
    """

    baseline: str
    metric: str
    change: str
    min_fraction: float = 0.99
    note: str = ""

    VALID_CHANGES = ("differs", "zero", "nonzero")

    def __post_init__(self) -> None:
        if self.change not in self.VALID_CHANGES:
            raise ExperimentError(
                f"[bite] change={self.change!r} is not one of {self.VALID_CHANGES}")
        if not 0.0 < self.min_fraction <= 1.0:
            raise ExperimentError(f"[bite] min_fraction must be in (0, 1], got {self.min_fraction}")


def load_bite_spec(profile_name: str) -> BiteSpec | None:
    """Read the optional [bite] block from config/profiles/<name>.toml.

    None means the profile has never been audited. That is not the same as
    "the profile is fine", and the runner refuses to use an unaudited profile
    as an experiment arm unless explicitly told to.
    """
    path = config.profiles_dir() / f"{profile_name}.toml"
    if not path.is_file():
        raise ExperimentError(f"No such profile: {path}")
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    b = raw.get("bite")
    if not b:
        return None
    try:
        return BiteSpec(
            baseline=b["baseline"],
            metric=b["metric"],
            change=b["change"],
            min_fraction=float(b.get("min_fraction", 0.99)),
            note=b.get("note", ""),
        )
    except KeyError as exc:
        raise ExperimentError(f"{path}: [bite] missing required key {exc}") from exc


# ---------------------------------------------------------------------------
# the experiment itself
# ---------------------------------------------------------------------------


@dataclass
class Acceptance:
    """Written before the run. `criteria` is prose on purpose -- it is read by a
    human when the results land, and forcing it into a machine predicate would
    only produce criteria shaped like predicates."""

    primary_metric: str
    criteria: str
    falsified_if: str = ""


@dataclass
class Experiment:
    id: str
    title: str
    hypothesis: str
    arms: list[str]
    control: str
    games: list[str]
    acceptance: Acceptance
    metrics: list[str] = field(default_factory=list)
    join_key: list[str] = field(default_factory=lambda: list(DEFAULT_JOIN_KEY))
    min_join_rate: float = DEFAULT_MIN_JOIN_RATE
    null_arm: bool = True
    notes: str = ""
    path: Path | None = None

    def resolved_games(self) -> list[str]:
        """`games = ["all"]` means every game with a config entry. Resolved at
        run time rather than stored, so adding a game does not require editing
        every experiment file."""
        if self.games == ["all"]:
            return config.list_games()
        return list(self.games)

    def resolved_arms(self) -> list[str]:
        """The control is always an arm, and always first: the sweep runs it
        before anything else so a broken toolchain fails on the reference rather
        than three hours into the ablation."""
        arms = [self.control] + [a for a in self.arms if a != self.control]
        return arms


def _require(d: dict, key: str, where: str):
    if key not in d:
        raise ExperimentError(f"{where}: missing required key {key!r}")
    return d[key]


def load(experiment_id: str) -> Experiment:
    path = experiments_dir() / f"{experiment_id}.toml"
    if not path.is_file():
        available = ", ".join(list_experiments()) or "(none)"
        raise ExperimentError(f"No experiment {experiment_id!r} in {experiments_dir()}. "
                              f"Available: {available}")
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    e = _require(raw, "experiment", str(path))
    a = _require(raw, "acceptance", str(path))

    exp = Experiment(
        id=_require(e, "id", str(path)),
        title=_require(e, "title", str(path)),
        hypothesis=_require(e, "hypothesis", str(path)),
        arms=list(_require(e, "arms", str(path))),
        control=_require(e, "control", str(path)),
        games=list(_require(e, "games", str(path))),
        metrics=list(e.get("metrics", [])),
        join_key=list(e.get("join_key", DEFAULT_JOIN_KEY)),
        min_join_rate=float(e.get("min_join_rate", DEFAULT_MIN_JOIN_RATE)),
        null_arm=bool(e.get("null_arm", True)),
        notes=e.get("notes", ""),
        acceptance=Acceptance(
            primary_metric=_require(a, "primary_metric", str(path)),
            criteria=_require(a, "criteria", str(path)),
            falsified_if=a.get("falsified_if", ""),
        ),
        path=path,
    )
    if exp.id != experiment_id:
        raise ExperimentError(
            f"{path}: id={exp.id!r} does not match its filename {experiment_id!r}. "
            "The filename is the address; a mismatch means a result would be filed "
            "under an experiment nobody can find.")
    if exp.control not in exp.arms:
        raise ExperimentError(f"{path}: control={exp.control!r} is not listed in arms")
    for arm in exp.arms:
        p = config.profiles_dir() / f"{arm}.toml"
        if not p.is_file():
            raise ExperimentError(f"{path}: arm {arm!r} has no profile at {p}")
    return exp


def list_experiments() -> list[str]:
    d = experiments_dir()
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.toml"))


def is_committed(exp: Experiment) -> bool:
    """Pre-registration check: has this definition been committed to git?

    An experiment whose definition is still dirty in the working tree can be
    edited after the numbers land, which is exactly what pre-registration
    exists to prevent. This reports; the runner decides what to do about it.
    """
    import subprocess
    if exp.path is None:
        return False
    try:
        out = subprocess.run(
            ["git", "-C", str(paths.repo_root()), "status", "--porcelain", "--", str(exp.path)],
            capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False
    return out.stdout.strip() == ""
