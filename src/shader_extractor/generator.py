"""Which shader toolchain produced the SPIR-V in a .foz.

Why this exists: A1.1's whole point is stratifying the corpus by `api` and
`cohort`, and `api` is still "unknown" in nine or more `config/games/*.toml`.
Filling it by hand means opening each game's Proton prefix and guessing. Filling
it from the corpus means reading what is actually in the databases.

Every SPIR-V module carries a generator magic word in its header, and
`fossilize-disasm --target asm --module-only` prints it as a `; Generator:` line.
That is a **fact about the shader**, and it is recorded as one.

**The mapping from generator to API is partial, and the partiality is the point.**
Measured on this corpus 2026-09-02:

    remnant2      Unknown(30017)                  (configured api = vkd3d)
    solcesto      Google ANGLE Shader Compiler
    cs2           Khronos Slang Compiler          (configured api = vulkan)
    mechabellum   Khronos; 0                      (configured api = vulkan)
    re6           Khronos; 0                      (configured api = dxvk)

Generator 0 appears under both a native-Vulkan title and a DXVK one, so it
**cannot** discriminate them. Any mapping that claimed otherwise would be
inventing a distinction the data does not support. So: known generators map to
an api; generator 0 and anything unrecognised map to nothing, and are reported
as unresolved for a human to decide. `detect()` never guesses, and `--write`
never writes a value it had to guess.
"""

from __future__ import annotations

import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from core import config, paths
from core.errors import TccError

from . import foz as foz_mod

GENERATOR_RE = re.compile(r"^;\s*Generator:\s*(.+?)\s*$", re.MULTILINE)

# Generator string -> api label. Only entries with evidence in this corpus or an
# unambiguous name are listed. Everything else stays unresolved on purpose.
#
#   30017 (0x7541) appears on remnant2, whose api is independently known to be
#   vkd3d-proton: it is a D3D12 title, and SB-0 recorded its shaders reading raw
#   64-bit GPU addresses out of descriptor heaps -- the vkd3d-proton signature.
GENERATOR_TO_API = {
    "Unknown(30017)": "vkd3d",
    "Google ANGLE Shader Compiler": "angle",
    "Khronos Glslang Reference Front End": "vulkan",
    "Google Shaderc over Glslang": "vulkan",
    "Khronos Slang Compiler": "vulkan",
}
# Generators that are real but say nothing about the API. Listed explicitly so
# that "we looked and it does not discriminate" is distinguishable from "we did
# not recognise this".
AMBIGUOUS_GENERATORS = {"Khronos"}

DEFAULT_SAMPLE = 24


class GeneratorError(TccError):
    pass


@dataclass
class Detection:
    game: str
    sampled: int = 0
    generators: dict[str, int] = field(default_factory=dict)
    api: str = ""
    confidence: str = "unresolved"   # exact | strong | weak | unresolved
    detail: str = ""

    @property
    def dominant(self) -> str:
        if not self.generators:
            return ""
        return max(self.generators.items(), key=lambda kv: kv[1])[0]


def _strip_version(generator: str) -> str:
    """`; Generator: Khronos Slang Compiler; 0` -> `Khronos Slang Compiler`.
    The trailing number is the generator's own version, which changes across
    game patches and is not what identifies the toolchain."""
    return generator.rsplit(";", 1)[0].strip() if ";" in generator else generator.strip()


def sample_generators(foz_path: Path, sample: int = DEFAULT_SAMPLE,
                      env: dict[str, str] | None = None) -> Counter:
    """Disassemble `sample` shader modules and tally their generators.

    Modules are taken in `fossilize-list` order rather than at random: the order
    is stable for a given database, so re-running gives the same answer, and a
    reproducible partial sample is worth more here than an unbiased one that
    changes every time. The count is reported so a reader can see how thin the
    sample is.
    """
    # sorted(), not set order: the sample must be the same on a re-run, or the
    # detection changes answer between two readings of the same database.
    hashes = sorted(foz_mod.list_hashes(foz_path, foz_mod.TAGS["modules"]))[:sample]
    if not hashes:
        raise GeneratorError(f"{foz_path}: database contains no shader modules")

    counts: Counter = Counter()
    with tempfile.TemporaryDirectory(prefix="tcc-generator-") as tmp:
        out = Path(tmp)
        args = ["--target", "asm", "--module-only"]
        for h in hashes:
            args += ["--filter-module", h]
        args += ["--output", str(out), str(foz_path)]
        foz_mod.run_tool("fossilize-disasm", args, env=env, timeout=900)
        for f in out.iterdir():
            if not f.is_file():
                continue
            head = f.read_text(encoding="utf-8", errors="replace")[:2048]
            m = GENERATOR_RE.search(head)
            if m:
                counts[_strip_version(m.group(1))] += 1
    return counts


def detect(game: str, foz_path: Path | None = None, sample: int = DEFAULT_SAMPLE,
           env: dict[str, str] | None = None) -> Detection:
    """Identify a game's shader toolchain from its corpus.

    Confidence is reported, never implied:
      exact   -- one recognised generator accounts for every sampled module
      strong  -- one recognised generator is >= 80% of the sample
      weak    -- a recognised generator leads but under 80%; mixed toolchains
      unresolved -- the dominant generator is ambiguous or unrecognised
    """
    if foz_path is None:
        from . import corpus as corpus_mod
        candidate = corpus_mod.corpus_foz(game)
        if not candidate.is_file():
            archive = sorted((paths.data_dir() / "foz" / game).glob("*.foz"))
            if not archive:
                raise GeneratorError(
                    f"{game}: no corpus and no archived .foz. Run `tcc collect --game {game}` "
                    f"then `tcc corpus build --game {game}`.")
            candidate = max(archive, key=lambda p: p.stat().st_size)
        foz_path = candidate

    counts = sample_generators(foz_path, sample=sample, env=env)
    det = Detection(game=game, sampled=sum(counts.values()), generators=dict(counts))
    dom = det.dominant
    if not dom:
        det.detail = "no generator line found in any sampled module"
        return det

    share = counts[dom] / det.sampled
    if dom in AMBIGUOUS_GENERATORS:
        det.detail = (
            f"dominant generator {dom!r} does not identify an API -- it appears on both "
            "native-Vulkan and DXVK titles in this corpus. Determine `api` another way.")
        return det
    if dom not in GENERATOR_TO_API:
        det.detail = (
            f"generator {dom!r} is not in the mapping table. Record it here with evidence "
            "before mapping it to an api; do not guess.")
        return det

    det.api = GENERATOR_TO_API[dom]
    det.confidence = "exact" if share == 1.0 else ("strong" if share >= 0.8 else "weak")
    det.detail = f"{counts[dom]}/{det.sampled} sampled modules ({share:.0%})"
    return det


def write_api(game: str, api: str) -> Path:
    """Set `api` in config/games/<game>.toml, in place.

    Deliberately a line edit rather than a TOML round-trip: these files carry
    hand-written comments explaining what is verified and what is a placeholder,
    and a round-trip would silently delete them.
    """
    path = config.games_dir() / f"{game}.toml"
    if not path.is_file():
        raise GeneratorError(f"No game config at {path}")
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(r'^(\s*api\s*=\s*)"[^"]*"(.*)$', re.MULTILINE)
    if not pattern.search(text):
        raise GeneratorError(f"{path}: no `api = \"...\"` line to update")
    new = pattern.sub(
        lambda m: f'{m.group(1)}"{api}"  # detected from SPIR-V generator, tcc corpus api-detect',
        text, count=1)
    path.write_text(new, encoding="utf-8")
    return path


def render(detections: list[Detection]) -> str:
    width = max((len(d.game) for d in detections), default=4)
    lines = [f"{'game'.ljust(width)}  {'api':<10} {'conf':<11} {'n':>3}  generator / note"]
    lines.append("-" * (width + 60))
    for d in detections:
        note = d.dominant if d.api else (d.detail or "-")
        lines.append(f"{d.game.ljust(width)}  {(d.api or '-'):<10} {d.confidence:<11} "
                     f"{d.sampled:>3}  {note}")
    return "\n".join(lines)
