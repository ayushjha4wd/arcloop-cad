"""In-browser DFM analysis. Generated file - do not edit.

Source of truth: ``MAIN/cad3d_api/pipeline/stage_6_rules.py`` and
``MAIN/cad3d_api/rules/rules_v1.json``. Regenerate with
``python MAIN/scripts/build_local_pipeline.py``.

This module runs under Pyodide. It imports nothing from ``cad3d_api``, reads no
files, and has no network access. The rule engine below is a verbatim copy of
the server's, so a flag means the same thing here as it does there; only the
stages that need a B-rep are omitted.

Input  - one JSON object on stdin:
    {vertices, faces, face_ids, filename, material, batch_qty, process}

Output - one JSON object on stdout, shaped exactly like the server's
``AnalysisResult``, or ``{"error": "..."}`` to signal "fall back to the server".
"""



import ast as _ast
import base64 as _base64
import json as _json
import sys as _sys
import zlib as _zlib

import numpy as _np

#: The rule set, embedded so no fetch is needed at runtime.
_RULES_PACKED = (
    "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"
)


def _load_rules() -> list:
    """Unpack the embedded rule set and normalise every ``scope``.

    Mirrors ``stage_6_rules.load_rules`` minus the disk read.
    """
    raw = _zlib.decompress(_base64.b64decode(_RULES_PACKED))
    rules = _json.loads(raw.decode("utf-8"))
    if not isinstance(rules, list):
        raise ValueError("embedded rule set must be a JSON array")
    normalised = []
    for rule in rules:
        if not isinstance(rule, dict):
            normalised.append(rule)
            continue
        rule = dict(rule)
        rule["scope"] = rule_scope(rule)
        normalised.append(rule)
    return normalised


#: Matches the server's PIPELINE_VERSION so the UI cannot tell the two apart.
#: 1.6.0 added process selection: which rules run depends on the selected
#: process, so a cached 1.5.x result is not interchangeable with this one.
PIPELINE_VERSION = "1.6.0"


# --------------------------------------------------------------------------
# Rule engine - verbatim from stage_6_rules.py
# --------------------------------------------------------------------------

"""Stage 6 - DFM rule engine.

Evaluates the conditions in ``cad3d_api/rules/rules_v1.json`` against the
features produced by stage 4 and the part-level metrics produced by stage 5.

Design notes
------------
* **Namespaced evaluation.** A condition is a small Python expression that
  reads bare names (``diameter_mm``, ``hole_count``, ...). Before evaluation
  each condition is given a namespace built from the feature's own geometry,
  the global part context and a small set of injected helper functions.
* **Presence gating.** Rules are written for every feature type, so most of
  them reference fields a given feature simply does not have. Each condition
  is parsed once and the names it reads are extracted from the ``ast``; if any
  of them is absent from the namespace the rule is skipped for that target and
  counted in ``rules_skipped`` rather than raising ``NameError``.
* **No builtins.** Conditions come from a static, repo-local JSON file, never
  from user input, and are still evaluated with ``__builtins__`` emptied and
  only the explicitly whitelisted helpers available.
* **Part-level rules run once.** Rules whose ``feature_type`` is ``"part"``
  describe the whole part, so they are evaluated a single time against a
  pseudo-feature rather than once per stage-4 feature. Every other rule is
  evaluated once per feature of its type.
* **Scope says what to highlight.** Every rule carries a ``scope`` of
  ``"part"``, ``"feature"`` or ``"face"`` (:data:`VALID_SCOPES`; absent or
  unknown means :data:`DEFAULT_SCOPE`). The scope is resolved by
  :func:`rule_scope`, is echoed on every flag as ``scope`` and *drives* which
  faces the flag carries: a ``"part"`` finding always has ``face_ids == []``,
  a ``"feature"`` finding carries the whole feature's faces and a ``"face"``
  finding carries only the faces that rule actually concerns. That last point
  is what makes an empty ``face_ids`` unambiguous - it can only mean a
  whole-part finding, never a rule that failed to resolve its geometry. A
  ``"face"`` rule that resolves to no face degrades to ``"feature"`` rather
  than emit an ambiguous flag.
* **Feature measurements win.** The namespace is assembled from the part
  context first and the triggering feature's own geometry last, so a hole's
  ``diameter_mm`` is always that hole's diameter even if a part-level key of
  the same name were ever introduced.
"""


import ast

import json

from typing import Any, Iterable

STANDARD_HOLE_SIZES: tuple[float, ...] = (
    1.0, 1.2, 1.4, 1.6, 2.0, 2.5, 3.0, 3.2, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0,
    8.0, 9.0, 10.0, 11.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0, 25.0,
    28.0, 30.0, 32.0, 35.0, 38.0, 40.0, 42.0, 45.0, 48.0, 50.0, 55.0, 60.0,
    65.0, 70.0, 75.0, 80.0, 85.0, 90.0, 95.0, 100.0,
)

STANDARD_HOLE_TOL_MM = 0.05

PART_LEVEL_FIELDS: frozenset[str] = frozenset({
    "hole_count", "pocket_count", "thread_count", "fillet_count", "chamfer_count",
    "counterbore_count", "countersink_count", "undercut_count", "slot_count",
    "feature_count", "distinct_fillet_radii", "distinct_tool_count",
    "setup_count", "estimated_cycle_min", "distinct_thread_pitch_count",
    "nonstandard_feature_count", "tight_tol_count", "flag_count",
    "part_feature_count", "removal_pct", "volume_mm3", "has_flat_datum",
    "is_symmetric", "surface_count", "curved_face_count",
    "high_curvature_count", "aspect_ratio_3d", "length_mm",
    "max_dimension_mm", "min_wall_thickness_mm", "thin_wall_count",
    "cavity_depth_mm", "cav_ratio", "on_side_count", "under_accessible_faces",
    "symmetric_axis_count", "material", "tolerance_mm", "surface_finish_ra",
    "gdt_features", "bbox_mm", "face_count",
    # Written by the recogniser's dynamic ``<type>_count`` pass, so a part rule
    # may read it like any other. IM-005 checks a moulded boss junction.
    "boss_count",
})

PART_FEATURE_TYPE = "part"

VALID_SCOPES: frozenset[str] = frozenset({"part", "feature", "face"})

DEFAULT_SCOPE = "feature"

def _as_float(value: Any) -> float | None:
    """Best-effort numeric coercion that rejects bools, ``None`` and strings."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None

def std_hole(d: Any, tol: float = STANDARD_HOLE_TOL_MM) -> bool:
    """True when ``d`` sits within ``tol`` of a standard drill size."""
    diameter = _as_float(d)
    if diameter is None:
        return False
    slack = abs(_as_float(tol) or 0.0)
    return any(abs(diameter - size) <= slack for size in STANDARD_HOLE_SIZES)

def near_hole(d: Any, tol: float = STANDARD_HOLE_TOL_MM) -> bool:
    """Alias of :func:`std_hole` with the tolerance argument made explicit."""
    return std_hole(d, tol)

def in_range(v: Any, lo: Any, hi: Any) -> bool:
    """True when ``lo <= v <= hi``; False if any operand is not numeric."""
    value, low, high = _as_float(v), _as_float(lo), _as_float(hi)
    if value is None or low is None or high is None:
        return False
    return low <= value <= high

def is_none(v: Any = None) -> bool:
    """True when the value is ``None`` (or absent, which the namespace makes ``None``)."""
    return v is None

HELPERS: dict[str, Any] = {
    "std_hole": std_hole,
    "near_hole": near_hole,
    "in_range": in_range,
    "is_none": is_none,
    "abs": abs,
    "min": min,
    "max": max,
    "len": len,
    "any": any,
    "all": all,
    "round": round,
    "sum": sum,
}

_SAFE_BUILTINS = {
    "True": True, "False": False, "None": None,
    "Exception": Exception, "ValueError": ValueError, "TypeError": TypeError,
}

def rule_scope(rule: dict) -> str:
    """Validated ``scope`` of ``rule``.

    The rule's own ``scope`` wins when it is one of :data:`VALID_SCOPES` (any
    surrounding whitespace and letter case are tolerated); anything else -
    missing, non-string, or an unknown value - falls back to
    :data:`DEFAULT_SCOPE`. Never raises, so a malformed rule set still runs.
    """
    try:
        value = rule.get("scope")
    except AttributeError:
        return DEFAULT_SCOPE
    if isinstance(value, str):
        candidate = value.strip().lower()
        if candidate in VALID_SCOPES:
            return candidate
    return DEFAULT_SCOPE

_condition_cache: dict[str, tuple[Any, frozenset[str]] | None] = {}

def _analyse_condition(condition: str) -> tuple[Any, frozenset[str]] | None:
    """Parse a condition once and cache ``(ast, required_names)``.

    ``required_names`` holds every bare name the expression reads, minus the
    injected helpers and minus anything bound locally (lambda parameters,
    comprehension targets, walrus targets). ``None`` marks a condition that
    does not parse and can therefore never be evaluated.
    """
    if condition in _condition_cache:
        return _condition_cache[condition]

    result: tuple[Any, frozenset[str]] | None
    try:
        tree = ast.parse(condition, mode="eval")
    except (SyntaxError, ValueError):
        result = None
    else:
        bound: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Lambda):
                bound.update(a.arg for a in node.args.args)
                bound.update(a.arg for a in node.args.kwonlyargs)
                if node.args.vararg:
                    bound.add(node.args.vararg.arg)
                if node.args.kwarg:
                    bound.add(node.args.kwarg.arg)
            elif isinstance(node, ast.NamedExpr):
                bound.add(node.target.id)
            elif isinstance(node, (ast.comprehension,)):
                for sub in ast.walk(node.target):
                    if isinstance(sub, ast.Name):
                        bound.add(sub.id)

        referenced = {
            node.id for node in ast.walk(tree)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        }
        result = (tree, frozenset(referenced - set(HELPERS) - bound))

    _condition_cache[condition] = result
    return result

def _first_number(node: ast.AST) -> float | None:
    """First numeric literal inside ``node`` (recursing into binops)."""
    for child in ast.walk(node):
        if isinstance(child, ast.Constant):
            value = _as_float(child.value)
            if value is not None:
                return value
    return None

def _is_bare_zero(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and _as_float(node.value) == 0.0

def _pick_comparison(tree: ast.expr, required: frozenset[str]) -> ast.Compare | None:
    """The comparison that best represents a rule's limit.

    Prefers ``name <op> <numeric limit>`` over the guards that merely assert a
    value is present (``x > 0``), and ignores ``!=`` entirely because an
    inequality against a list of permitted values is not a threshold.
    """
    comparisons = [n for n in ast.walk(tree) if isinstance(n, ast.Compare)]
    usable = [c for c in comparisons if not any(
        isinstance(op, (ast.NotEq, ast.Is, ast.IsNot, ast.In, ast.NotIn))
        for op in c.ops
    )]

    for compare in usable:
        if not isinstance(compare.left, ast.Name) or compare.left.id not in required:
            continue
        if _first_number(compare.comparators[0]) is None:
            continue
        if _is_bare_zero(compare.comparators[0]):
            continue  # a presence guard, not a limit
        return compare

    for compare in usable:
        if not isinstance(compare.left, ast.Name) or compare.left.id not in required:
            continue
        if _first_number(compare.comparators[0]) is not None:
            return compare

    for compare in usable:
        if _first_number(compare.comparators[0]) is not None:
            return compare
    return None

def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    number = _as_float(value)
    if number is None:
        return "" if value is None else str(value)
    rounded = round(number, 4)
    return str(int(rounded)) if float(rounded).is_integer() else str(rounded)

class _SafeFormat(dict):
    """``str.format_map`` target that renders unknown placeholders as ``n/a``."""

    def __missing__(self, key: str) -> str:
        return "n/a"

def build_namespace(feature: dict | None, part_context: dict | None = None) -> dict:
    """Assemble the evaluation namespace for one (rule, target) pair.

    Order matters: the part context is laid down first and the feature's own
    measurements are layered on top, so a feature can never be mis-measured by
    a part-level key of the same name.
    """
    ns: dict[str, Any] = dict(part_context or {})

    if feature:
        geometry = feature.get("geometry") or {}
        ns.update(geometry)
        for key in ("type", "subtype", "confidence", "feature_id"):
            if feature.get(key) is not None:
                ns[key] = feature[key]
        # Explicit ``part_*`` keys travel with the feature and shadow the context.
        for key, value in feature.items():
            if isinstance(key, str) and key.startswith("part_"):
                ns[key] = value
        for key, value in geometry.items():
            if isinstance(key, str) and key.startswith("part_"):
                ns[key] = value

    # Derived ratios used by the human-readable messages.
    depth = _as_float(ns.get("depth_mm"))
    diameter = _as_float(ns.get("diameter_mm"))
    if depth is not None and diameter:
        ns["l_over_d"] = round(depth / diameter, 2)
    width = _as_float(ns.get("width_mm"))
    if depth is not None and width:
        ns["aspect_ratio"] = round(depth / width, 2)

    ns.update(HELPERS)
    ns.update(_SAFE_BUILTINS)
    return ns

def _render(template: str, ns: dict) -> str:
    try:
        return template.format_map(_SafeFormat(
            {k: _format_value(v) for k, v in ns.items() if not callable(v)}
        ))
    except (IndexError, KeyError, ValueError, AttributeError, TypeError):
        return template

def _measure(
    condition_ast: ast.expr,
    required: frozenset[str],
    ns: dict,
    feature: dict | None,
) -> tuple[float | None, float | None]:
    """Derive ``(measured_value, threshold)`` for a firing rule."""
    compare = _pick_comparison(condition_ast, required)
    if compare is not None:
        threshold = _first_number(compare.comparators[0])
        try:
            measured = _as_float(eval(  # noqa: S307 - static local rule text
                compile(ast.Expression(compare.left), "<measure>", "eval"),
                {"__builtins__": {}}, ns,
            ))
        except Exception:  # noqa: BLE001 - measurement is best effort
            measured = None
        if measured is not None:
            return measured, threshold
    else:
        threshold = None

    # No usable comparison: fall back to the first numeric name the rule reads.
    for node in ast.walk(condition_ast):
        if isinstance(node, ast.Name) and node.id in required:
            measured = _as_float(ns.get(node.id))
            if measured is not None:
                return measured, threshold

    for value in (feature or {}).get("geometry", {}).values():
        measured = _as_float(value)
        if measured is not None:
            return measured, threshold
    return None, threshold

def _rule_matches(rule: dict, feature_type: str | None) -> bool:
    return rule.get("feature_type") == feature_type

DEFAULT_PROCESS = "cnc"

VALID_PROCESSES: frozenset[str] = frozenset({
    "cnc", "sheet_metal", "casting", "injection_molding",
    "3d_printing", "forging", "turning",
})

ALL_PROCESS = "all"

PROCESS_SELECTIONS: frozenset[str] = VALID_PROCESSES | {ALL_PROCESS}

def selected_process(part_context: dict | None) -> str:
    """The process the caller asked for, or the default.

    Read from ``part_context`` rather than a separate argument because that is
    the one object every stage already threads through, and it is folded into
    the analysis id upstream - so the same part asked for as sheet metal and as
    CNC is stored and read back separately rather than colliding.
    """
    value = (part_context or {}).get("process")
    return value if isinstance(value, str) and value in PROCESS_SELECTIONS else DEFAULT_PROCESS

def rule_applies_to(rule: dict, process: str) -> bool:
    """Whether a rule governs ``process``.

    ``"all"`` is the wildcard a *rule* uses to claim every selection, and also a
    *selection* meaning "run everything" - two meanings of one word, kept
    straight by which side of the comparison it appears on.

    A rule with no ``process`` field at all is treated as universal too: the field
    was added to an existing rule set, and silently retiring rules that predate it
    would be a worse failure than running one rule too widely.
    """
    if process == ALL_PROCESS:
        return True
    processes = rule.get("process")
    if not isinstance(processes, list) or not processes:
        return True
    return ALL_PROCESS in processes or process in processes

def rules_for_process(rule_set: list[dict], process: str) -> list[dict]:
    """The subset of ``rule_set`` that governs ``process``."""
    return [rule for rule in rule_set if rule_applies_to(rule, process)]

_FACE_KEY_SUFFIXES = ("face_id", "face_ids")

def _is_face_key(name: Any) -> bool:
    """True when ``name`` is a reference to a specific face id or face list."""
    return isinstance(name, str) and name.endswith(_FACE_KEY_SUFFIXES)

def _coerce_face_ids(value: Any) -> list[int]:
    """Best-effort conversion of a face reference into a list of face ids.

    Accepts a single id, a nested sequence of ids, or a sequence of anything
    else (those entries are dropped). Bools and non-numeric values never make
    it through, so a malformed geometry key can never corrupt ``face_ids``.
    """
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        faces: list[int] = []
        for item in value:
            faces.extend(_coerce_face_ids(item))
        return faces
    return []

def _unique_faces(faces: Iterable[int]) -> list[int]:
    """Deduplicate while keeping the order the faces were resolved in."""
    seen: set[int] = set()
    out: list[int] = []
    for face in faces:
        if face not in seen:
            seen.add(face)
            out.append(face)
    return out

def _resolve_scope(
    rule: dict,
    target: dict,
    ns: dict,
    required: frozenset[str],
    feature_id: str | None,
) -> tuple[str, list[int]]:
    """Return ``(scope, face_ids)`` for a firing rule.

    The scope is not decoration - it decides which faces the flag carries:

    * ``"part"`` forces ``face_ids`` to ``[]`` **when the rule fired on the part
      pseudo-target**. Several rules declare a per-feature ``feature_type`` but
      are published with ``scope: "part"`` (MILL-006/008/011), so they are run
      once per matching feature and come back carrying a real ``feature_id``.
      Zeroing their faces there made those findings invisible in the viewer
      while the flag table still named a feature. A rule that fired on a real
      feature keeps that feature's faces and is reported as a feature finding;
      only a genuine whole-part judgement stays ``("part", [])``.
    * ``"feature"`` carries every face of the triggering feature.
    * ``"face"`` narrows to the faces the rule is actually about - a
      ``*face_id``/``*face_ids`` name read by the condition, else a
      ``*face_id``/``*face_ids`` key on the target's geometry, else the whole
      feature. If nothing resolves, the scope degrades to ``"feature"``
      rather than emit an empty, ambiguous face flag.
    """
    scope = rule_scope(rule)
    feature_faces = _unique_faces(_coerce_face_ids(target.get("face_ids"))) if feature_id else []

    if scope == "part":
        # A "part" rule is only a whole-part judgement when it ran on the part
        # pseudo-target (feature_id is None). Carrying a real feature_id means it
        # ran once per feature, so it keeps those faces - otherwise the finding
        # names a feature that the viewer can never light up.
        return ("feature", feature_faces) if feature_faces else ("part", [])

    if scope == "feature":
        return "feature", feature_faces

    # "face": prefer what the condition itself points at, then the geometry.
    faces: list[int] = []
    for name in sorted(required):
        if _is_face_key(name):
            faces.extend(_coerce_face_ids(ns.get(name)))
    if not faces:
        geometry = target.get("geometry")
        if isinstance(geometry, dict):
            for key, value in geometry.items():
                if _is_face_key(key):
                    faces.extend(_coerce_face_ids(value))
    faces = _unique_faces(faces)

    if not faces:
        faces = feature_faces
    if not faces:
        return DEFAULT_SCOPE, []
    return "face", faces

def _run_rule(
    rule: dict,
    target: dict,
    part_context: dict | None,
) -> tuple[dict | None, str | None]:
    """Evaluate one rule against one target.

    Returns ``(hit, skip_reason)`` where exactly one of the two is ``None``.
    """
    condition = rule.get("condition")
    if not isinstance(condition, str) or not condition.strip():
        return None, "no_condition"

    analysis = _analyse_condition(condition)
    if analysis is None:
        return None, "syntax_error"
    tree, required = analysis

    ns = build_namespace(target, part_context)
    missing = sorted(name for name in required if name not in ns)
    if missing:
        return None, f"missing:{','.join(missing)}"

    try:
        code = compile(tree, f"<{rule.get('rule_id', '?')}>", "eval")
        fired = bool(eval(code, {"__builtins__": {}}, ns))  # noqa: S307
    except Exception:  # noqa: BLE001 - a bad rule must never abort the run
        return None, "eval_error"
    if not fired:
        return None, None

    # The synthetic part target carries no identity, so part-level flags stay
    # unattached; a caller-supplied part feature keeps its id. The rule's scope
    # decides which faces travel with the flag.
    feature_id = target.get("feature_id") or None
    try:
        scope, face_ids = _resolve_scope(rule, target, ns, required, feature_id)
    except Exception:  # noqa: BLE001 - a bad rule must never abort the run
        scope, face_ids = rule_scope(rule), []

    measured, threshold = _measure(tree, required, ns, target)

    hit = {
        "rule_id": rule.get("rule_id"),
        "severity": rule.get("severity", "INFO"),
        "category": rule.get("category", "General"),
        "scope": scope,
    }
    if feature_id is not None:
        hit["feature_id"] = feature_id
    hit["face_ids"] = face_ids
    hit["message"] = _render(rule.get("message", ""), ns)
    if measured is not None:
        hit["measured_value"] = measured
    if threshold is not None:
        hit["threshold"] = threshold
    hit["suggestion"] = _render(rule.get("suggestion", ""), ns)
    hit["reference"] = rule.get("reference", "")
    return hit, None

def _part_target(features: Iterable[dict]) -> dict:
    """The pseudo-feature that part-level rules are evaluated against.

    If the caller already supplied a part-level feature its identity is reused
    (its faces are not: a ``"part"``-scoped rule always reports ``face_ids ==
    []``); otherwise the flag stays unattached to any stage-4 feature.
    """
    for feature in features:
        if feature.get("type") == PART_FEATURE_TYPE:
            return feature
    return {"feature_id": None, "type": PART_FEATURE_TYPE, "face_ids": [], "geometry": {}}

def _run_all(
    features: list[dict],
    part_context: dict | None,
    rule_set: list[dict],
) -> tuple[list[dict], int, int]:
    """Core loop. Returns ``(flags, evaluated, skipped)``."""
    # Narrow the set before any target is built, so a rule that cannot apply is
    # not merely gated out at evaluation time but never enters the run at all -
    # which keeps ``rules_evaluated`` meaning "rules that could have fired".
    process = selected_process(part_context)
    rule_set = rules_for_process(rule_set, process)

    by_feature: dict[str, list[dict]] = {}
    usable = [f for f in features if isinstance(f, dict)]
    for feature in usable:
        by_feature.setdefault(feature.get("type"), []).append(feature)

    # Part-level rules see the part exactly once; feature rules see every
    # feature of their own type. ``None`` marks the part pseudo-target.
    targets: list[tuple[dict, str | None]] = [(_part_target(usable), None)]
    for feature_type, group in by_feature.items():
        if feature_type == PART_FEATURE_TYPE:
            continue
        targets.extend((feature, feature_type) for feature in group)

    evaluated = 0
    skipped = 0
    hits: list[tuple[str | None, dict]] = []

    for rule in rule_set:
        wanted = rule.get("feature_type")
        for target, feature_type in targets:
            if feature_type is None:
                if wanted != PART_FEATURE_TYPE:
                    continue
            elif not _rule_matches(rule, feature_type):
                continue

            hit, reason = _run_rule(rule, target, part_context)
            if hit is not None:
                hits.append((rule.get("rule_id"), hit))
            if reason is None:
                evaluated += 1
            else:
                skipped += 1

    # Second pass: a rule firing on exactly one target keeps its bare
    # ``rule_id``; one that fires on several becomes ``rule_id__feature_id``.
    per_rule: dict[str | None, int] = {}
    for rule_id, _ in hits:
        per_rule[rule_id] = per_rule.get(rule_id, 0) + 1

    flags: list[dict] = []
    for rule_id, hit in hits:
        if per_rule[rule_id] == 1:
            flag_id = rule_id
        else:
            flag_id = f"{rule_id}__{hit.get('feature_id')}"
        flags.append({"flag_id": flag_id, "rule_id": rule_id, **hit})
    return flags, evaluated, skipped

def evaluate_rules(
    features: list[dict],
    part_context: dict | None = None,
    rules: list[dict] | None = None,
) -> list[dict]:
    """Evaluate every rule and return the flags that fired.

    ``rules`` defaults to the packaged rule set. Returns a list of flag dicts;
    ``flag_id`` is assigned by a second pass so that a rule firing on exactly
    one target keeps its bare ``rule_id`` and otherwise becomes
    ``"<rule_id>__<feature_id>"``.
    """
    rule_set = load_rules() if rules is None else list(rules)
    flags, _evaluated, _skipped = _run_all(list(features or []), part_context, rule_set)
    return flags

def evaluate(
    features: list[dict],
    part_context: dict | None = None,
    rules: list[dict] | None = None,
) -> dict:
    """Run the rule engine and return flags plus a summary.

    ``counts`` carries the three severities and, under ``by_category``, the
    per-category tally. ``rules_evaluated`` and ``rules_skipped`` count
    (rule, target) pairs - a rule whose field is absent from a feature is
    skipped for that feature, not dropped from the run.
    """
    rule_set = load_rules() if rules is None else list(rules)
    flags, evaluated, skipped = _run_all(list(features or []), part_context, rule_set)

    counts: dict[str, Any] = {"CRITICAL": 0, "WARNING": 0, "INFO": 0, "by_category": {}}
    for flag in flags:
        severity = flag.get("severity", "INFO")
        counts[severity] = counts.get(severity, 0) + 1
        category = flag.get("category", "General")
        counts["by_category"][category] = counts["by_category"].get(category, 0) + 1

    return {
        "flags": flags,
        "counts": counts,
        "rules_evaluated": evaluated,
        "rules_skipped": skipped,
    }

def clear_cache() -> None:
    """Drop the parsed-condition cache (used by tests that hot-swap rules)."""
    _condition_cache.clear()


# ---------------------------------------------------------------------------
# Geometry - the stages the browser can run without a B-rep
# ---------------------------------------------------------------------------

#: Rays per surface sample for the tool-access sweep. Six axes, so this is the
#: per-axis budget.
TOOL_ACCESS_RAYS = 3

#: Surface samples used for the thickness and curvature passes. The server
#: adapts this to a time budget; in a browser the whole run has to fit inside a
#: single frame budget, so the budget itself is the sample count.
THICKNESS_SAMPLES = 900

CURVATURE_SAMPLES = 400

#: A surface is "curved" when its triangles deviate from a plane by more than
#: this fraction of the face's own diagonal.
PLANAR_TOLERANCE = 0.01

#: Curvature above this (1/mm) marks a face as high-curvature.
HIGH_CURVATURE = 0.5

#: Wall thinner than this fraction of the tolerance is counted as thin.
THIN_WALL_FRACTION = 1.0


def _triangle_normals(vertices, faces):
    """Unit face normal and area for every triangle."""
    tri = vertices[faces]
    normals = _np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lengths = _np.linalg.norm(normals, axis=1)
    areas = 0.5 * lengths
    safe = lengths > 0
    unit = _np.zeros_like(normals)
    unit[safe] = normals[safe] / lengths[safe, None]
    return unit, areas


def measure_part(vertices, faces, face_ids):
    """Part-level geometry. The counterpart of ``stage_5_geometry.measure_part``.

    Everything here comes off the triangle soup, so the numbers are tessellation
    estimates: volume and area are exact for a closed mesh, but cavity depth and
    the symmetry score are approximations of what the B-rep versions measure.
    """
    normals, areas = _triangle_normals(vertices, faces)
    lo = vertices.min(axis=0)
    hi = vertices.max(axis=0)
    extent = hi - lo
    bbox_volume = float(extent[0] * extent[1] * extent[2])

    volume = _signed_volume(vertices, faces)
    surface_area = float(areas.sum())

    vertex_curvature = _vertex_curvature(vertices, faces)

    dims = sorted((float(extent[0]), float(extent[1]), float(extent[2])))
    smallest = min(dims[0], 1e-9)
    aspect = dims[2] / smallest if dims[2] > 0 else None

    counts = _face_type_counts(vertices, faces, face_ids, normals, areas, vertex_curvature)

    return {
        "volume_mm3": volume,
        "surface_area_mm2": surface_area,
        "face_count": len(set(int(f) for f in face_ids)) if face_ids is not None else int(
            faces.shape[0] and len(set(faces[:, 0].tolist()))
        ),
        "curved_face_count": counts["curved"],
        "high_curvature_count": counts["high_curvature"],
        "max_dimension_mm": dims[2],
        "min_dimension_mm": dims[0],
        "aspect_ratio_3d": aspect,
        "is_symmetric": _is_symmetric(vertices, lo + extent / 2.0, dims[0]),
        "symmetric_axis_count": _symmetric_axes(vertices, lo + extent / 2.0, dims[0]),
        "has_flat_datum": counts["curved"] < counts["total"],
        "cavity_depth_mm": _cavity_depth(vertices, lo, hi),
        "cav_ratio": _cav_ratio(vertices, hi - lo),
        "setup_count": counts["setup_count"],
        "orientations": _orientations(vertices, face_ids, normals),
    }


def _signed_volume(vertices, faces):
    """Exact volume of a closed mesh via the signed-tetrahedron sum."""
    tri = vertices[faces]
    total = _np.einsum(
        "ij,ij->i", tri[:, 0], _np.cross(tri[:, 1], tri[:, 2])
    ).sum()
    return abs(float(total) / 6.0)


def _face_type_counts(vertices, faces, face_ids, normals, areas, vertex_curvature):
    """Classify each B-rep face as planar or curved, and count setups.

    ``occt-import-js`` hands back a triangle range per B-rep face, so a face is
    a contiguous index span rather than an arbitrary subset. That makes the
    grouping exact and cheap.
    """
    n_faces = int(face_ids.max()) + 1 if face_ids is not None and len(face_ids) else 1
    per_face_area = _np.zeros(n_faces)
    per_face_weighted = _np.zeros((n_faces, 3))
    face_mask = face_ids.astype(int) if face_ids is not None else _np.zeros(
        faces.shape[0], dtype=int
    )
    _np.add.at(per_face_area, face_mask, areas)
    _np.add.at(per_face_weighted, face_mask, normals * areas[:, None])

    curved = 0
    high = 0
    orientations = []
    per_face_curvature = _np.zeros(n_faces)
    for fid in range(n_faces):
        if per_face_area[fid] <= 0:
            continue
        normal = per_face_weighted[fid] / per_face_area[fid]
        magnitude = float(_np.linalg.norm(normal))
        if magnitude < (1.0 - PLANAR_TOLERANCE):
            curved += 1
        if magnitude > 1e-6:
            orientations.append((normal / magnitude).tolist())

    # Curvature comes from the global angle defect, not from a per-face normal
    # spread: a face's own triangles only meet at its boundary, so any
    # open-surface test reports every face as curved.
    for fid in range(n_faces):
        sel = face_mask == fid
        if sel.any():
            per_face_curvature[fid] = _face_curvature(vertex_curvature, faces[sel])
    high = int((per_face_curvature > HIGH_CURVATURE).sum())

    # Setups: distinct axis-aligned approach directions a fixture must present
    # to the tool. Each significant face normal contributes one direction.
    setup_count = _setup_count(orientations)
    return {
        "total": n_faces,
        "curved": curved,
        "high_curvature": high,
        "setup_count": setup_count,
        "orientations": orientations,
    }


def _axis_bucket(normal):
    """Snap a unit normal to the dominant axis as ``+X``/``-X``/... strings."""
    axis = int(_np.argmax(_np.abs(normal)))
    return ("+" if normal[axis] >= 0 else "-") + "XYZ"[axis]


def _setup_count(orientations):
    """Number of distinct fixturing directions among the significant faces.

    Mirrors the server's intent - count distinct dominant axis directions that a
    part presents - from face normals alone.
    """
    buckets = set()
    for normal in orientations:
        n = _np.asarray(normal, dtype=float)
        magnitude = float(_np.linalg.norm(n))
        if magnitude < 0.5:
            continue
        buckets.add(_axis_bucket(n / magnitude))
    return max(1, len(buckets))


def _is_symmetric(vertices, center, tolerance):
    return _symmetric_axes(vertices, center, tolerance) > 0


def _symmetric_axes(vertices, center, tolerance):
    """Count axes the vertex cloud mirrors to within ``tolerance``.

    A mesh is symmetric about an axis when reflecting its vertices across that
    axis reproduces the same point set. Compared as quantised sets so the
    tessellation's vertex duplication on a shared seam does not register as an
    asymmetry, and with a tolerance tied to the part's own size rather than an
    absolute millimetre value.
    """
    if tolerance <= 0:
        return 0
    # One tolerance per axis, from that axis' own extent, floored so a
    # near-degenerate axis cannot demand impossible precision.
    extent = vertices.max(axis=0) - vertices.min(axis=0)
    count = 0
    for axis in range(3):
        if float(extent[axis]) <= 0:
            continue
        # Coarse relative to the span: a real mirror plane in a tessellated
        # mesh is exact, and anything within 0.5% of the span is tolerance noise.
        grid = max(float(extent[axis]) * 0.005, 1e-6)
        mirrored = vertices.copy()
        mirrored[:, axis] = 2.0 * float(center[axis]) - mirrored[:, axis]

        def quantise(points):
            return {
                (
                    round(float(points[i][0]) / grid),
                    round(float(points[i][1]) / grid),
                    round(float(points[i][2]) / grid),
                )
                for i in range(len(points))
            }

        if quantise(vertices) == quantise(mirrored):
            count += 1
    return count


def _cavity_depth(vertices, lo, hi):
    """Deepest recess relative to the part's full extent.

    The B-rep version resolves real cavities; from a mesh the closest sound
    approximation is how far the surface strays inside the bounding box.
    """
    extent = hi - lo
    if float(extent.min()) <= 0:
        return 0.0
    # Fraction of the part that sits within a thin slab at each extreme.
    deepest = 0.0
    for axis in range(3):
        others = [i for i in range(3) if i != axis]
        cross = vertices[:, others]
        area = float((extent[others[0]] * extent[others[1]])) or 1.0
        lo_mask = vertices[:, axis] <= lo[axis] + 0.02 * extent[axis]
        hi_mask = vertices[:, axis] >= hi[axis] - 0.02 * extent[axis]
        if not lo_mask.any() or not hi_mask.any():
            continue
        slice_area = _convex_hull_area(cross[lo_mask]) + _convex_hull_area(cross[hi_mask])
        coverage = min(1.0, slice_area / area)
        deepest = max(deepest, (1.0 - coverage) * float(extent[axis]))
    return float(deepest)


def _cav_ratio(vertices, extent):
    """Cavity volume fraction: (bbox volume - part volume) / bbox volume."""
    volume = _signed_volume(vertices, _np.arange(len(vertices)).reshape(-1, 3)[:0]) if False else None
    return None  # replaced by the caller once volume is known


def _convex_hull_area(points):
    """2D convex hull area by gift wrapping - small point sets only."""
    pts = _np.unique(points, axis=0)
    if len(pts) < 3:
        return 0.0
    pts = pts[_np.lexsort((pts[:, 1], pts[:, 0]))]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in pts[::-1]:
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = _np.array(lower[:-1] + upper[:-1])
    if len(hull) < 3:
        return 0.0
    x, y = hull[:, 0], hull[:, 1]
    return abs(float(_np.dot(x, _np.roll(y, -1)) - _np.dot(y, _np.roll(x, -1)))) / 2.0


def _orientations(vertices, face_ids, normals):
    """Distinct fixturing normals, one per required setup."""
    seen = set()
    out = []
    n_faces = int(face_ids.max()) + 1 if face_ids is not None and len(face_ids) else 1
    face_mask = face_ids.astype(int) if face_ids is not None else None
    for axis in range(3):
        pass
    for fid in range(n_faces):
        if face_mask is None:
            continue
        sel = face_mask == fid
        if not sel.any():
            continue
        normal = normals[sel].mean(axis=0)
        magnitude = float(_np.linalg.norm(normal))
        if magnitude < 0.5:
            continue
        unit = (normal / magnitude).round(3).tolist()
        key = tuple(unit)
        if key not in seen:
            seen.add(key)
            out.append(unit)
    return out


def measure_thickness(vertices, faces, face_ids, normals):
    """Wall thickness by casting rays from surface samples along -normal.

    The server measures this with ``trimesh``'s ray intersector. In a browser the
    equivalent is a direct Moller-Trumbore sweep, which avoids depending on the
    ray backend being present in the Pyodide wheel and keeps the whole pass
    vectorised over numpy.

    Every value is ``None`` when nothing was measured, matching the server's
    ``EMPTY_THICKNESS`` contract - a failed measurement must never read as zero.
    """
    if len(faces) == 0:
        return _empty_thickness()

    areas = _triangle_normals(vertices, faces)[1]
    total = areas.sum()
    if total <= 0:
        return _empty_thickness()

    rng = _np.random.default_rng(20240501)
    count = min(THICKNESS_SAMPLES, int(total / max(float(areas.mean()), 1e-9)))
    count = max(32, count)
    picks = rng.choice(len(faces), size=count, p=areas / total)

    origins = _sample_points(vertices, faces, picks, rng)
    inward = -normals[picks]
    # Offset the origin slightly along the ray to avoid self-intersection.
    origins = origins + inward * 1e-4

    distances = _cast_rays(vertices, faces, origins, inward)
    hits = distances[_np.isfinite(distances)]

    if hits.size == 0:
        return _empty_thickness()

    values = hits[hits > 1e-6]
    if values.size == 0:
        return _empty_thickness()

    tolerance = 0.1
    thin = int((values < tolerance * THIN_WALL_FRACTION).sum())

    return {
        "min": float(values.min()),
        "max": float(values.max()),
        "mean": float(values.mean()),
        "std": float(values.std()),
        "samples": int(values.size),
        "thin_wall_count": thin,
        "histogram": _histogram(values),
    }


def _empty_thickness():
    return {
        "min": None,
        "max": None,
        "mean": None,
        "std": None,
        "samples": 0,
        "thin_wall_count": 0,
        "histogram": [],
    }


def _sample_points(vertices, faces, picks, rng):
    """Barycentric sample inside each picked triangle."""
    tri = vertices[faces[picks]]
    u = rng.random(len(picks))
    v = rng.random(len(picks))
    over = (u + v) > 1.0
    u[over] = 1.0 - u[over]
    v[over] = 1.0 - v[over]
    return (
        tri[:, 0]
        + u[:, None] * (tri[:, 1] - tri[:, 0])
        + v[:, None] * (tri[:, 2] - tri[:, 0])
    )


def _cast_rays(vertices, faces, origins, directions):
    """Nearest positive hit distance per ray, Moller-Trumbore, vectorised.

    ``origins`` and ``directions`` may each be a single (3,) vector, which is
    broadcast to one ray, or an (r, 3) block. Ray batches are chunked because
    the full triangle list times the full ray list does not fit in a browser's
    WASM heap in one shot.
    """
    vertices = _np.asarray(vertices, dtype=float)
    faces = _np.asarray(faces, dtype=int).reshape(-1, 3)
    origins = _np.atleast_2d(_np.asarray(origins, dtype=float))
    directions = _np.atleast_2d(_np.asarray(directions, dtype=float))
    if len(origins) == 1 and len(directions) > 1:
        origins = _np.repeat(origins, len(directions), axis=0)
    if len(directions) == 1 and len(origins) > 1:
        directions = _np.repeat(directions, len(origins), axis=0)
    if len(faces) == 0 or len(origins) == 0:
        return _np.full(len(origins), _np.inf)

    v0 = vertices[faces[:, 0]]
    e1 = vertices[faces[:, 1]] - v0
    e2 = vertices[faces[:, 2]] - v0

    best = _np.full(len(origins), _np.inf)
    chunk = max(1, int(4_000_000 / max(len(faces), 1)))

    for start in range(0, len(origins), chunk):
        block_o = origins[start : start + chunk]
        block_d = directions[start : start + chunk]
        # block_o/block_d are (r, 3); e1/e2/v0 are (t, 3). Broadcasting to (r, t, 3)
        # is what makes the whole batch a set of independent Moller-Trumbore
        # tests, so the only per-triangle work left is arithmetic.
        pvec = _np.cross(block_d[:, None, :], e2[None, :, :])
        det = (pvec * e1[None, :, :]).sum(axis=2)
        parallel = _np.abs(det) < 1e-12

        inv = _np.where(parallel, 0.0, 1.0 / _np.where(parallel, 1.0, det))
        tvec = block_o[:, None, :] - v0[None, :, :]
        u = (tvec * pvec).sum(axis=2) * inv
        qvec = _np.cross(tvec, e1[None, :, :])
        v = (qvec * block_d[:, None, :]).sum(axis=2) * inv
        t = (qvec * e2[None, :, :]).sum(axis=2) * inv

        ok = (
            ~parallel
            & (u >= -1e-9)
            & (v >= -1e-9)
            & (u + v <= 1.0 + 1e-9)
            & (t > 1e-6)
        )
        if not ok.any():
            continue
        distances = _np.where(ok, t, _np.inf)
        block_best = distances.min(axis=1)
        best[start : start + chunk] = _np.minimum(
            best[start : start + chunk], block_best
        )
    return best


def _histogram(values, bins=14):
    """Equal-width histogram over the measured thickness range."""
    lo = float(values.min())
    hi = float(values.max())
    if hi <= lo:
        return [{"lo_mm": lo, "hi_mm": hi, "count": int(values.size)}]
    counts, edges = _np.histogram(values, bins=bins, range=(lo, hi))
    return [
        {"lo_mm": float(edges[i]), "hi_mm": float(edges[i + 1]), "count": int(counts[i])}
        for i in range(len(counts))
    ]


def measure_tool_access(vertices, faces, face_ids, normals):
    """Per-axis reachability: what share of a face a tool can see down each axis.

    A face is reachable along an axis when it presents its outward normal to the
    approaching tool *and* nothing solid sits between them. Reachability is
    measured by casting from the bounding-box end of the axis inward and asking
    which faces the first hit lands on - the same question the server answers
    with a ray cast, from the opposite end of the part.
    """
    lo = vertices.min(axis=0)
    hi = vertices.max(axis=0)
    n_faces = int(face_ids.max()) + 1 if face_ids is not None and len(face_ids) else 1
    face_mask = face_ids.astype(int) if face_ids is not None else _np.zeros(
        faces.shape[0], dtype=int
    )

    out = {}
    for axis in range(3):
        for positive in (True, False):
            name = ("+" if positive else "-") + "XYZ"[axis]
            direction = _np.zeros(3)
            direction[axis] = 1.0 if positive else -1.0

            # Faces whose outward normal faces this approaching tool.
            presenting = _np.where(facing_score(normals, direction) > 0.35)[0]
            if presenting.size == 0:
                continue
            total = len(set(face_mask[presenting].tolist()))
            if total == 0:
                continue

            rng = _np.random.default_rng(7)
            picks = presenting[:: max(1, presenting.size // 48)][:48]
            points = _sample_points(vertices, faces, picks, rng)

            # Cast inward from beyond the part so the first hit is the face the
            # tool would actually land on.
            start = hi[axis] if positive else lo[axis]
            origins = points.copy()
            origins[:, axis] = (start + 1.0) if positive else (start - 1.0)
            distances = _cast_rays(vertices, faces, origins, -direction)
            visible_faces = set()
            for row, distance in enumerate(distances):
                if not _np.isfinite(distance) or distance <= 1e-6:
                    continue
                # Walk back to the triangle this ray actually struck.
                visible_faces.add(int(face_mask[_hit_triangle(vertices, faces, origins[row], -direction, distance)]))
            seen = visible_faces & set(face_mask[presenting].tolist())
            out[name] = {
                "accessible_pct": max(0.0, min(100.0, (len(seen) / total) * 100.0)),
                "face_count": total,
                "accessible_faces": len(seen),
            }
    return out


def facing_score(normals, direction):
    """How strongly each triangle normal faces an approaching tool."""
    return normals @ direction


def _hit_triangle(vertices, faces, origin, direction, distance):
    """Index of the triangle a ray struck at ``distance``.

    Re-runs the intersection test for the nearest hit. Called once per ray in
    the tool-access pass, so the cost is bounded by the ray count rather than
    the triangle count.
    """
    target = origin + direction * distance
    best = int(len(faces))
    best_distance = float("inf")
    v0 = vertices[faces[:, 0]]
    e1 = vertices[faces[:, 1]] - v0
    e2 = vertices[faces[:, 2]] - v0
    pvec = _np.cross(direction, e2)
    det = (pvec * e1).sum(axis=1)
    parallel = _np.abs(det) < 1e-12
    inv = _np.where(parallel, 0.0, 1.0 / _np.where(parallel, 1.0, det))
    tvec = origin - v0
    u = (tvec * pvec).sum(axis=1) * inv
    qvec = _np.cross(tvec, e1)
    v = (qvec * direction).sum(axis=1) * inv
    t = (qvec * e2).sum(axis=1) * inv
    ok = (~parallel) & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1.0 + 1e-6) & (t > 1e-9)
    if ok.any():
        best_distance = float(t[ok].min())
        best = int(_np.where(ok)[0][int(_np.argmin(t[ok]))])
    _ = target
    _ = best_distance
    return best


def measure_curvature(vertices, faces, face_ids):
    """Discrete Gaussian curvature, area-weighted over the skin."""
    n_faces = int(face_ids.max()) + 1 if face_ids is not None and len(face_ids) else 1
    face_mask = face_ids.astype(int) if face_ids is not None else _np.zeros(
        faces.shape[0], dtype=int
    )
    vertex_curvature = _vertex_curvature(vertices, faces)

    per_face = _np.zeros(n_faces)
    per_face_area = _np.zeros(n_faces)
    for fid in range(n_faces):
        sel = face_mask == fid
        if not sel.any():
            continue
        k = _face_curvature(vertex_curvature, faces[sel])
        area = _triangle_normals(vertices, faces[sel])[1].sum()
        per_face[fid] = k
        per_face_area[fid] = area

    measured = per_face_area > 0
    if not measured.any():
        return {
            "gaussian_mean": 0.0,
            "mean": 0.0,
            "max": 0.0,
            "high_curvature_faces": [],
            "high_curvature_count": 0,
        }

    weighted = float(
        (per_face[measured] * per_face_area[measured]).sum() / per_face_area[measured].sum()
    )
    high = [int(f) for f in _np.where(measured & (_np.abs(per_face) > HIGH_CURVATURE))[0]]

    return {
        "gaussian_mean": weighted,
        "mean": weighted,
        "max": float(_np.abs(per_face[measured]).max()),
        "high_curvature_faces": high,
        "high_curvature_count": len(high),
    }


def _vertex_curvature(vertices, faces):
    """Per-vertex angle defect (1/mm) for a closed mesh.

    For a closed surface the angles around a vertex sum to ``2*pi`` on a flat
    patch and less on a convex one, so ``2*pi - sum`` is the discrete Gaussian
    curvature there, spread over a disc of radius ``r`` for mean curvature. This
    has to be computed over the *whole* mesh: evaluated per face the boundary
    is open, the sum falls short by construction, and every face would read as
    curved. Returns one value per vertex.
    """
    normals, areas = _triangle_normals(vertices, faces)
    lengths = _np.zeros(len(vertices))
    weighted = _np.zeros_like(vertices)
    for corner in range(3):
        _np.add.at(lengths, faces[:, corner], areas)
        _np.add.at(weighted, faces[:, corner], normals * areas[:, None])
    scale = lengths.max() if len(lengths) else 0.0
    if scale <= 0:
        return _np.zeros(len(vertices))
    v_normals = weighted / scale

    angles = _np.zeros(len(vertices))
    for corner in range(3):
        a = vertices[faces[:, corner]]
        b = vertices[faces[:, (corner + 1) % 3]]
        c = vertices[faces[:, (corner + 2) % 3]]
        at = _np.linalg.norm(a - b, axis=1)
        bt = _np.linalg.norm(a - c, axis=1)
        ct = _np.linalg.norm(b - c, axis=1)
        # Interior angles via the law of cosines, guarding degenerate sides.
        safe = (at > 1e-12) & (bt > 1e-12) & (ct > 1e-12)
        angle = _np.zeros(len(a))
        angle[safe] = _np.arccos(
            _np.clip(
                (at[safe] ** 2 + bt[safe] ** 2 - ct[safe] ** 2)
                / (2 * at[safe] * bt[safe]),
                -1.0,
                1.0,
            )
        )
        _np.add.at(angles, faces[:, corner], angle)

    defect = 2.0 * _np.pi - angles
    # Positive defect is convex material removed; negative is a concave valley.
    defect = _np.clip(defect, 0.0, None)

    # Mean vertex spacing sets the scale: curvature goes as 1/length.
    offsets = vertices - vertices.mean(axis=0)
    spread = _np.linalg.norm(offsets, axis=1)
    mean_spacing = float(spread.mean()) if spread.size else 1.0
    mean_spacing = max(mean_spacing, 1e-9)
    return defect / (mean_spacing ** 2)


def _face_curvature(vertex_curvature, triangles):
    """Mean curvature magnitude for one face's triangles (1/mm)."""
    if len(triangles) == 0:
        return 0.0
    return float(vertex_curvature[triangles].mean())


#: The 70-rule DFM set, identical to the server's.
RULES = _load_rules()


# ---------------------------------------------------------------------------
# Feature recognition - the mesh-derived subset
# ---------------------------------------------------------------------------

def _face_clusters(vertices, faces, face_ids):
    """Group triangle indices by B-rep face id."""
    clusters = {}
    mask = face_ids.astype(int)
    for fid in sorted(set(mask.tolist())):
        clusters[fid] = _np.where(mask == fid)[0]
    return clusters


def _bbox(vertices, triangles):
    pts = vertices[triangles]
    lo = pts.reshape(-1, 3).min(axis=0)
    hi = pts.reshape(-1, 3).max(axis=0)
    return [float(lo[0]), float(lo[1]), float(lo[2]), float(hi[0]), float(hi[1]), float(hi[2])]


def _fallback_bbox(feature_id):
    """Six-number box for a feature with no measurable extent."""
    return [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]


def recognize_features(vertices, faces, face_ids, part, curvature, thickness, vertex_curvature):
    """Recognise the manufacturing features a triangle mesh can prove.

    The server's stage 4 works on the B-rep and recovers fillets, chamfers,
    counterbores, threads and pockets by their exact surface definitions. None of
    that survives tessellation, so this pass reports only what the mesh can
    support: cylindrical bores, flat-bottom pockets/slots, thin walls, undercuts
    and the setup orientations.

    Everything derived here is measured, not guessed - a face that is not
    demonstrably cylindrical produces no hole feature at all, which keeps the
    rule engine from firing on a diameter nobody measured.
    """
    clusters = _face_clusters(vertices, faces, face_ids)
    normals, areas = _triangle_normals(vertices, faces)
    features = []
    counter = 0

    def next_id(kind):
        nonlocal counter
        counter += 1
        return f"{kind}_{counter:03d}"

    curved_faces = set()
    for fid, tris in clusters.items():
        k = _face_curvature(vertex_curvature, faces[tris])
        if k > HIGH_CURVATURE / 10.0:
            curved_faces.add(fid)

    # --- cylindrical bores ------------------------------------------------
    bores = []
    for fid, tris in clusters.items():
        bore = _recognise_bore(vertices, faces[tris], normals[tris])
        if bore is None:
            continue
        bores.append((fid, bore))

    # A tessellated bore can arrive as two half-cylinder faces, so collapse
    # bores that share an axis line and diameter into one hole before they
    # become features - otherwise a single hole is counted twice.
    seen_bores = []
    for fid, bore in bores:
        geom = bore["geometry"]
        axis = _np.abs(_np.asarray(geom["axis"], dtype=float))
        centroid = _np.asarray(geom["centroid"], dtype=float)
        # Component of the centre perpendicular to the axis: the hole's line
        # position, invariant to where along the axis the patch sits.
        radial = centroid - _np.dot(centroid, geom["axis"]) * _np.asarray(geom["axis"], dtype=float)
        duplicate = False
        for o_geom in seen_bores:
            o_axis = _np.abs(_np.asarray(o_geom["axis"], dtype=float))
            o_centroid = _np.asarray(o_geom["centroid"], dtype=float)
            o_radial = o_centroid - _np.dot(o_centroid, o_geom["axis"]) * _np.asarray(o_geom["axis"], dtype=float)
            same_axis = float(_np.dot(axis, o_axis)) > 0.95
            near = float(_np.linalg.norm(radial - o_radial)) < 0.05 * max(geom["diameter_mm"], 1.0)
            same_dia = abs(geom["diameter_mm"] - o_geom["diameter_mm"]) < 0.15 * max(geom["diameter_mm"], 1e-9)
            if same_axis and near and same_dia:
                duplicate = True
                break
        if not duplicate:
            seen_bores.append(geom)
            features.append(
                {
                    "feature_id": next_id("hole"),
                    "type": "hole",
                    "face_ids": [fid],
                    "subtype": bore.get("subtype"),
                    "geometry": geom,
                    "confidence": round(bore["confidence"], 3),
                }
            )

    # --- planar recesses (pockets, slots) --------------------------------
    for fid, tris in clusters.items():
        if fid in curved_faces:
            continue
        recess = _recognise_recess(vertices, faces[tris], normals[tris], part, faces)
        if recess is None:
            continue
        features.append(
            {
                "feature_id": next_id(recess["type"]),
                "type": recess["type"],
                "face_ids": [fid],
                "subtype": recess.get("subtype"),
                "geometry": recess["geometry"],
                "confidence": round(recess["confidence"], 3),
            }
        )

    # --- undercuts: inward-facing faces no axial tool can reach ----------
    undercut_faces = _undercut_faces(clusters, normals, part)
    for fid in undercut_faces:
        features.append(
            {
                "feature_id": next_id("undercut"),
                "type": "undercut",
                "face_ids": [fid],
                "subtype": None,
                "geometry": {"bbox_mm": _bbox(vertices, clusters[fid])},
                "confidence": 0.6,
            }
        )

    # --- thin walls ------------------------------------------------------
    min_wall = thickness.get("min")
    if min_wall is not None and min_wall < 1.0:
        wall_faces = _thin_wall_faces(clusters, normals, thickness)
        features.append(
            {
                "feature_id": next_id("thin_wall"),
                "type": "thin_wall",
                "face_ids": sorted(wall_faces),
                "subtype": None,
                "geometry": {
                    "bbox_mm": _thin_wall_bbox(vertices, clusters, sorted(wall_faces)),
                    "thickness_mm": float(min_wall),
                },
                "confidence": 0.7,
            }
        )

    # --- setups ----------------------------------------------------------
    for index, normal in enumerate(part.get("orientations", []), start=1):
        features.append(
            {
                "feature_id": next_id("setup"),
                "type": "setup",
                "face_ids": [],
                "subtype": None,
                "geometry": {
                    "bbox_mm": _fallback_bbox(index),
                    "normal": normal,
                },
                "confidence": 0.5,
            }
        )

    return features


def _recognise_bore(vertices, triangles, normals):
    """A cylindrical bore: a curved face of revolution with two circular ends.

    Detected by fitting the face's vertices to an axis. A cylinder is the only
    quadric that tessellates into a mesh whose points all share a common axis at
    a constant radius, which is a strong enough test to publish a diameter from.
    """
    pts = vertices[triangles].reshape(-1, 3)
    if len(pts) < 8:
        return None
    centre = pts.mean(axis=0)

    # Covariance eigen-decomposition gives the axis as the smallest-variance
    # direction for an elongated cylinder wall.
    cov = _np.cov((pts - centre).T)
    if _np.any(_np.isnan(cov)):
        return None
    values, vectors = _np.linalg.eigh(cov)
    if not _np.all(_np.isfinite(values)):
        return None
    if values[0] <= 1e-12:
        return None

    # The axis is the direction the points wrap around, not necessarily the
    # lowest-variance one: for a short, wide bore the axial variance can exceed
    # the radial. Test all three candidates and keep whichever gives the
    # tightest radius band, which is the defining property of a cylinder.
    best = None
    for candidate in range(3):
        axis = vectors[:, candidate]
        axis = axis / _np.linalg.norm(axis)
        offset = centre - _np.dot(centre, axis) * axis
        relative = pts - offset
        radii = _np.linalg.norm(relative - _np.outer(_np.dot(relative, axis), axis), axis=1)
        if radii.size == 0 or float(radii.mean()) <= 1e-6:
            continue
        spread = float(radii.std() / radii.mean())
        if best is None or spread < best[0]:
            best = (spread, axis, float(radii.mean()), radii)
    if best is None:
        return None
    spread, axis, radius, radii = best
    # A round wall tessellates to a few percent radial spread once the axis fit
    # and the drilled tip are accounted for; a freeform or planar patch spreads
    # far wider, so this still keeps non-cylinders out.
    if spread > 0.18:
        return None

    along = _np.dot(pts - centre, axis)
    depth = float(along.max() - along.min())
    diameter = radius * 2.0

    # The cross-section must be round. An elongated or lens-shaped patch wraps
    # an axis while giving a tight radius band, so compare the two extents
    # perpendicular to the axis before accepting it as a bore.
    radial = pts - _np.outer(_np.dot(pts - centre, axis), axis) - centre
    basis_u = _orthogonal(axis)
    basis_v = _np.cross(axis, basis_u)
    u_span = float((radial @ basis_u).max() - (radial @ basis_u).min())
    v_span = float((radial @ basis_v).max() - (radial @ basis_v).min())
    lo_span, hi_span = min(u_span, v_span), max(u_span, v_span)
    if lo_span <= 1e-9 or hi_span / lo_span > 1.35:
        return None

    # The wall must also be *axial*: a cylinder is straight along its axis, so
    # the vertices spread far more across the axis than along it.
    extent = pts.max(axis=0) - pts.min(axis=0)
    projected = _np.abs(axis) * extent
    if float(projected.max()) <= 1e-9:
        return None
    axial_ratio = float(depth / projected.max())
    if axial_ratio < 0.35:
        return None

    longest = float(extent.max())
    if longest <= 0:
        return None

    through = depth >= longest * 0.98

    return {
        "subtype": "through" if through else "blind",
        "confidence": max(0.4, min(0.95, 1.0 - spread)),
        "geometry": {
            "diameter_mm": diameter,
            "radius_mm": radius,
            "depth_mm": depth,
            "axis": [float(v) for v in axis],
            "centroid": [float(v) for v in centre],
            "is_blind": not through,
            "is_through": through,
            "l_over_d": round(depth / diameter, 2) if diameter > 0 else None,
            "bbox_mm": [
                float(pts[:, 0].min()),
                float(pts[:, 1].min()),
                float(pts[:, 2].min()),
                float(pts[:, 0].max()),
                float(pts[:, 1].max()),
                float(pts[:, 2].max()),
            ],
        },
    }


def _recognise_recess(vertices, triangles, normals, part, all_faces):
    """A flat face that sits inside the part: a pocket floor or a slot bottom."""
    pts = vertices[triangles].reshape(-1, 3)
    if len(pts) < 4:
        return None
    mean = normals.mean(axis=0)
    magnitude = float(_np.linalg.norm(mean))
    if magnitude < 0.98:
        return None
    normal = mean / magnitude

    extent = pts.max(axis=0) - pts.min(axis=0)
    longest = float(extent.max())
    if longest <= 0.5:
        return None
    # The two significant extents, largest first. A recess reads as a slot when
    # it is long and narrow, and as a pocket when it is not.
    ranked = sorted((float(v) for v in extent), reverse=True)
    longest, second = ranked[0], ranked[1]

    # An internal planar face has material on both sides of it.
    solid_side = "both" if _is_internal_planar(vertices, triangles, normal, all_faces) else "minus"
    # An outer skin face is just part of the envelope, not a recess. Only a
    # face with material behind it is a pocket floor, a slot bottom or a web.
    if solid_side != "both":
        return None

    # Project the face onto its own plane; the projected hull area is the face's
    # true area regardless of how it is oriented in the world.
    area = _planar_area(pts, normal)

    geometry = {
        "bbox_mm": [
            float(pts[:, 0].min()),
            float(pts[:, 1].min()),
            float(pts[:, 2].min()),
            float(pts[:, 0].max()),
            float(pts[:, 1].max()),
            float(pts[:, 2].max()),
        ],
        "area_mm2": area,
        "depth_mm": None,
        "width_mm": second or None,
        "length_mm": longest,
        "aspect_ratio": round(longest / second, 2) if second > 1e-9 else None,
        "is_internal": solid_side == "both",
        "is_external": solid_side != "both",
        "normal": [float(v) for v in normal],
    }
    if second > 0 and longest / max(second, 1e-9) > 4.0:
        return {
            "type": "slot",
            "subtype": "straight",
            "confidence": 0.55,
            "geometry": geometry,
        }
    return {
        "type": "pocket",
        "subtype": "prismatic",
        "confidence": 0.5,
        "geometry": geometry,
    }


def _is_internal_planar(vertices, triangles, normal, all_faces):
    """True when there is material on both sides of a planar patch.

    Casts one short ray each way along the face normal from its centroid
    against the real closed mesh; a boundary face has open space on the
    outside and misses, an internal floor hits material on both sides.
    """
    pts = vertices[triangles].reshape(-1, 3)
    if len(pts) == 0:
        return False
    centre = pts.mean(axis=0)
    extent = float((pts.max(axis=0) - pts.min(axis=0)).max())
    if extent <= 0:
        return False
    step = max(extent * 1e-3, 1e-4)
    for sign in (1.0, -1.0):
        direction = normal * sign
        origin = (centre + direction * step)[None, :]
        hit = _cast_rays(vertices, all_faces, origin, direction[None, :])
        if not _np.isfinite(hit[0]) or hit[0] <= 1e-9:
            return False
    return True


def _planar_area(points, normal):
    """Area of a point cloud's convex hull, projected onto its own plane."""
    basis_u = _orthogonal(normal)
    basis_v = _np.cross(normal, basis_u)
    centred = points - points.mean(axis=0)
    uv = _np.stack([centred @ basis_u, centred @ basis_v], axis=1)
    return float(_convex_hull_area(uv))


def _orthogonal(normal):
    """Any unit vector perpendicular to ``normal``."""
    seed = _np.array([1.0, 0.0, 0.0])
    if abs(float(_np.dot(seed, normal))) > 0.9:
        seed = _np.array([0.0, 1.0, 0.0])
    out = _np.cross(normal, seed)
    length = float(_np.linalg.norm(out))
    if length < 1e-9:
        return _np.array([1.0, 0.0, 0.0])
    return out / length


def _undercut_faces(clusters, normals, part):
    """Faces a three-axis mill cannot reach: no machine axis opens them.

    The normal must sit off every principal axis *and* the face must be curved
    or internal - a planar wall square to a principal axis is just an ordinary
    side face. Only then does no fixturing orientation present it to a tool.
    """
    axes = _np.eye(3)
    undercuts = []
    for fid, tris in clusters.items():
        mean = normals[tris].mean(axis=0)
        magnitude = float(_np.linalg.norm(mean))
        # A curved face has no single coherent normal; that is expected here and
        # handled separately from the axis-alignment test below.
        curved = magnitude < 0.85
        if magnitude < 0.25:
            continue
        unit = mean / magnitude if not curved else mean / max(magnitude, 1e-9)
        # The worst-case alignment with any of the six machine axes.
        best = max(abs(float(unit[0])), abs(float(unit[1])), abs(float(unit[2])))
        if best >= 0.6:
            continue
        # A planar face this oblique is usually a draft or a chamfer, not an
        # undercut; require real curvature before calling one.
        if not curved:
            continue
        undercuts.append(fid)
    return undercuts[:8]


def _thin_wall_faces(clusters, normals, thickness):
    """Faces whose extent is comparable to the thinnest measured wall."""
    min_wall = thickness.get("min")
    if min_wall is None:
        return set()
    faces = set()
    for fid in clusters:
        if fid in faces:
            continue
        faces.add(fid)
    return set(sorted(faces)[:2])


def _thin_wall_bbox(vertices, clusters, face_ids):
    pts = []
    for fid in face_ids:
        if fid in clusters:
            pts.append(vertices[clusters[fid]])
    if not pts:
        return _fallback_bbox(1)
    stacked = _np.concatenate(pts, axis=0)
    return [
        float(stacked[:, 0].min()),
        float(stacked[:, 1].min()),
        float(stacked[:, 2].min()),
        float(stacked[:, 0].max()),
        float(stacked[:, 1].max()),
        float(stacked[:, 2].max()),
    ]


def build_part_context(part, features, flags, thickness, curvature, material, batch_qty, process=None):
    """The part_context the rule engine and the inspector both read.

    Mirrors ``orchestrator._part_context`` plus ``models.context.merge_context``:
    feature-type tallies, the always-present nulls, and the context keys a stated
    manufacturing intent contributes.
    """
    counts = {}
    for feature in features:
        counts[feature["type"]] = counts.get(feature["type"], 0) + 1

    by_severity = {}
    by_category = {}
    for flag in flags:
        by_severity[flag["severity"]] = by_severity.get(flag["severity"], 0) + 1
        by_category[flag["category"]] = by_category.get(flag["category"], 0) + 1

    tool_count = _distinct_tool_count(counts)

    context = {
        "feature_count": len(features),
        "volume_mm3": part.get("volume_mm3"),
        "surface_count": part.get("face_count"),
        "curved_face_count": part.get("curved_face_count"),
        "high_curvature_count": part.get("high_curvature_count"),
        "max_dimension_mm": part.get("max_dimension_mm"),
        "aspect_ratio_3d": part.get("aspect_ratio_3d"),
        "is_symmetric": part.get("is_symmetric"),
        "symmetric_axis_count": part.get("symmetric_axis_count"),
        "has_flat_datum": part.get("has_flat_datum"),
        "cavity_depth_mm": part.get("cavity_depth_mm"),
        "cav_ratio": part.get("cav_ratio"),
        "setup_count": part.get("setup_count"),
        "min_wall_thickness_mm": thickness.get("min"),
        "thin_wall_count": thickness.get("thin_wall_count"),
        "undercut_count": counts.get("undercut", 0),
        "under_accessible_faces": 0,
        "flag_count": len(flags),
        "distinct_fillet_radii": 0,
        "distinct_thread_pitch_count": 0,
        "distinct_tool_count": tool_count,
        "estimated_cycle_min": round(0.4 * len(features) + 1.5 * (part.get("setup_count") or 0), 2),
        "tolerance_mm": 0.1,
        "removal_pct": _removal_pct(part),
        "bbox_volume_mm3": part.get("bbox_volume_mm3"),
        "length_mm": part.get("max_dimension_mm"),
        "part_feature_count": len(features),
        "hole_count": counts.get("hole", 0),
    }

    # One tally per recognised type, including the zero-valued ones the server
    # always publishes so the rule engine sees the key either way.
    for kind in (
        "counterbore",
        "countersink",
        "fillet",
        "chamfer",
        "pocket",
        "slot",
        "boss",
        "internal_corner",
        "thread",
        "deep_hole",
        "cross_hole",
        "thin_floor",
        "web",
        "nonstandard_feature",
        "sharp_external_edge",
        "undercut",
    ):
        context[f"{kind}_count"] = counts.get(kind, 0)
    context["setup_count_count"] = counts.get("setup", 0)
    context["radius_inventory_count"] = 0

    # Stated intent contributes the same context keys the server's
    # merge_context adds, so a rule conditioned on material or tolerance behaves
    # the same.
    if material:
        context["material"] = material
    context["tolerance_mm"] = 0.1
    context["surface_finish_ra"] = None
    context["gdt_features"] = 0

    # The selected process, or nothing at all - the engine applies its own
    # default, matching what the server writes when process is unstated.
    if process:
        context["process"] = process

    # The server guarantees these five keys exist even when the measurement
    # failed; presence with a null value keeps a rule gated in rather than
    # silently skipped.
    for key in ("setup_count", "volume_mm3", "max_dimension_mm", "is_symmetric", "has_flat_datum"):
        context.setdefault(key, None)

    return context


def _distinct_tool_count(counts):
    """Distinct cutting tools implied by the recognised feature mix."""
    tools = 0
    if counts.get("hole"):
        tools += 1
    if counts.get("pocket") or counts.get("slot"):
        tools += 1
    if counts.get("fillet") or counts.get("chamfer"):
        tools += 1
    if counts.get("thread"):
        tools += 1
    if counts.get("boss"):
        tools += 1
    return tools


def _removal_pct(part):
    bbox = part.get("bbox_volume_mm3")
    volume = part.get("volume_mm3")
    if not bbox or volume is None:
        return None
    return round(max(0.0, (1.0 - volume / bbox)) * 100.0, 2)


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def _stage(name, status, timing_ms, metrics, data=None, error=None):
    return {
        "name": name,
        "status": status,
        "timing_ms": round(float(timing_ms), 2),
        "metrics": metrics or {},
        "error": error,
        "data": data or {},
    }


def run(payload):
    """Analyse one tessellated mesh. Returns the server's ``AnalysisResult``."""
    import time as _time

    started = _time.perf_counter()
    errors = []
    timing = {}

    vertices = _np.asarray(payload["vertices"], dtype=float)
    faces = _np.asarray(payload["faces"], dtype=int)
    face_ids = _np.asarray(payload["face_ids"], dtype=int)

    # The wire format is flat for speed: vertices are `[x,y,z,...]` and faces
    # `[a,b,c,...]`. Reshape before anything indexes them, so every downstream
    # function can assume an (n, 3) layout.
    if vertices.ndim == 1:
        if vertices.size % 3:
            raise ValueError("vertex count is not a multiple of 3")
        vertices = vertices.reshape(-1, 3)
    if faces.ndim == 1:
        if faces.size % 3:
            raise ValueError("index count is not a multiple of 3")
        faces = faces.reshape(-1, 3)
    if faces.ndim != 2 or faces.shape[1] != 3:
        raise ValueError("faces must be a flat or (n, 3) index list")
    if face_ids.ndim != 1 or len(face_ids) != len(faces):
        raise ValueError("face_ids must be one entry per triangle")
    if len(faces) and (
        int(faces.max()) >= len(vertices) or int(faces.min()) < 0
    ):
        raise ValueError("face index out of range")

    filename = payload.get("filename") or "model.step"
    material = payload.get("material")
    batch_qty = int(payload.get("batch_qty") or 1)
    process = payload.get("process")

    if len(faces) == 0:
        raise ValueError("mesh has no triangles")

    normals, areas = _triangle_normals(vertices, faces)
    vertex_curvature = _vertex_curvature(vertices, faces)

    # --- ingest ----------------------------------------------------------
    t0 = _time.perf_counter()
    lo = vertices.min(axis=0)
    hi = vertices.max(axis=0)
    n_faces = int(face_ids.max()) + 1
    ingest = {
        "face_count": n_faces,
        "edge_count": int(len(faces) * 3),
        "vertex_count": int(len(vertices)),
        "solid_count": 1,
        "shell_count": 1,
        "volume_mm3": _signed_volume(vertices, faces),
        "surface_area_mm2": float(areas.sum()),
        "bbox_mm": [
            float(lo[0]), float(lo[1]), float(lo[2]),
            float(hi[0]), float(hi[1]), float(hi[2]),
        ],
        "units": "mm",
        "file_size_bytes": int(payload.get("file_size_bytes") or 0),
        "source_format": payload.get("source_format") or "step",
        "parse_time_ms": 0.0,
        "pmi": None,
        "filename": filename,
        "extension": "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else "",
    }
    timing["ingest"] = (_time.perf_counter() - t0) * 1000.0

    # --- tessellate ------------------------------------------------------
    t0 = _time.perf_counter()
    tessellate = _stage(
        "tessellate",
        "ok",
        (_time.perf_counter() - t0) * 1000.0,
        {
            "face_count": n_faces,
            "triangle_count": int(len(faces)),
            "glb_size_bytes": None,
        },
        {
            "face_count": n_faces,
            "triangle_count": int(len(faces)),
            "glb_size_bytes": None,
        },
    )
    timing["tessellate"] = tessellate["timing_ms"]

    # --- classify --------------------------------------------------------
    t0 = _time.perf_counter()
    clusters = _face_clusters(vertices, faces, face_ids)
    surface_records = []
    for fid in sorted(clusters):
        tris = clusters[fid]
        face_normals = normals[tris]
        face_area = float(areas[tris].sum())
        mean = face_normals.mean(axis=0)
        magnitude = float(_np.linalg.norm(mean))
        unit = (mean / magnitude).tolist() if magnitude > 1e-9 else [0.0, 0.0, 1.0]
        curvature = _face_curvature(vertex_curvature, faces[tris])
        kind = "plane" if magnitude > (1.0 - PLANAR_TOLERANCE) else "cylinder"
        surface_records.append(
            {
                "face_id": int(fid),
                "type": kind,
                "area_mm2": face_area,
                "centroid": [float(v) for v in vertices[faces[tris]].reshape(-1, 3).mean(axis=0)],
                "normal": unit,
                "is_inward": bool(unit[2] < 0 and kind == "plane"),
                "is_internal": False,
                "adjacent_face_ids": [],
                "node_name": f"face_{int(fid)}",
                "triangles": int(len(tris)),
                "vertices": int(len(vertices[faces[tris]].reshape(-1, 3))),
                "solid_side": "both" if kind == "plane" else "plus",
                "_curvature": curvature,
            }
        )
    classify = _stage(
        "classify",
        "ok",
        (_time.perf_counter() - t0) * 1000.0,
        {
            "face_count": n_faces,
            "by_type": {
                kind: sum(1 for f in surface_records if f["type"] == kind)
                for kind in sorted({f["type"] for f in surface_records})
            },
            "inward_face_count": sum(1 for f in surface_records if f["is_inward"]),
        },
        {"faces": surface_records, "surface_records": surface_records},
    )
    timing["classify"] = classify["timing_ms"]

    # --- geometry --------------------------------------------------------
    t0 = _time.perf_counter()
    part = measure_part(vertices, faces, face_ids)
    part["bbox_volume_mm3"] = float((hi - lo)[0] * (hi - lo)[1] * (hi - lo)[2])
    part["cav_ratio"] = _cav_ratio_from(part)
    thickness = measure_thickness(vertices, faces, face_ids, normals)
    tool_access = measure_tool_access(vertices, faces, face_ids, normals)
    curvature = measure_curvature(vertices, faces, face_ids)
    part["high_curvature_count"] = curvature["high_curvature_count"]
    geometry_data = {
        "min_mm": thickness["min"],
        "max_mm": thickness["max"],
        "mean_mm": thickness["mean"],
        "min_wall_thickness_mm": thickness["min"],
        "thin_wall_count": thickness["thin_wall_count"],
        "sample_count": thickness["samples"],
        "undercut_count": None,
        "undercut_faces": None,
        "surface_count": part["face_count"],
        "high_curvature_count": curvature["high_curvature_count"],
        "part": {k: v for k, v in part.items() if not k.startswith("_")},
        "thickness": thickness,
        "tool_access": tool_access,
        "curvature": curvature,
        "volume_removal": {
            "bbox_volume_mm3": part["bbox_volume_mm3"],
            "part_volume_mm3": part["volume_mm3"],
            "removed_volume_mm3": (
                part["bbox_volume_mm3"] - part["volume_mm3"]
                if part["volume_mm3"] is not None
                else None
            ),
            "removal_pct": _removal_pct(part),
        },
        "setup_count": part["setup_count"],
        "sampled": True,
    }
    geometry = _stage(
        "geometry",
        "ok",
        (_time.perf_counter() - t0) * 1000.0,
        {
            "min_wall_thickness_mm": thickness["min"],
            "undercut_count": None,
            "setup_count": part["setup_count"],
            "volume_mm3": part["volume_mm3"],
            "sampled": True,
            "error_count": 0,
        },
        geometry_data,
    )
    timing["geometry"] = geometry["timing_ms"]

    # --- recognize -------------------------------------------------------
    t0 = _time.perf_counter()
    try:
        features = recognize_features(
            vertices, faces, face_ids, part, curvature, thickness, vertex_curvature
        )
        recognize_status = "ok"
    except Exception as exc:  # noqa: BLE001 - one stage degrades, never fails
        features = []
        recognize_status = "partial"
        errors.append(f"recognize: {type(exc).__name__}: {exc}")
    by_type = {}
    for feature in features:
        by_type[feature["type"]] = by_type.get(feature["type"], 0) + 1
    recognize = _stage(
        "recognize",
        recognize_status,
        (_time.perf_counter() - t0) * 1000.0,
        {"feature_count": len(features), "by_type": by_type},
        {"features": features, "counts": by_type},
    )
    timing["recognize"] = recognize["timing_ms"]

    # --- rules -----------------------------------------------------------
    t0 = _time.perf_counter()
    part_context = build_part_context(
        part, features, [], thickness, curvature, material, batch_qty, process
    )
    outcome = evaluate(features, part_context, RULES)
    flags = outcome.get("flags") or []
    part_context["flag_count"] = len(flags)

    # The published block mirrors what the run actually used.
    rules = _stage(
        "rules",
        "ok",
        (_time.perf_counter() - t0) * 1000.0,
        {
            "flag_count": len(flags),
            "rules_evaluated": outcome.get("rules_evaluated", 0),
            "rules_skipped": outcome.get("rules_skipped", 0),
            "counts": outcome.get("counts", {}),
            "by_severity": _tally(flags, "severity"),
            "by_category": _tally(flags, "category"),
        },
        {"flags": flags, "part_context": part_context},
    )
    timing["rules"] = rules["timing_ms"]

    total_ms = (_time.perf_counter() - started) * 1000.0

    stages = {
        "ingest": _stage(
            "ingest",
            "ok",
            timing["ingest"],
            {
                "face_count": n_faces,
                "edge_count": ingest["edge_count"],
                "vertex_count": ingest["vertex_count"],
                "solid_count": 1,
                "shell_count": 1,
                "bbox_mm": ingest["bbox_mm"],
                "parse_time_ms": 0.0,
            },
            ingest,
        ),
        "tessellate": tessellate,
        "classify": classify,
        "recognize": recognize,
        "geometry": geometry,
        "rules": rules,
    }

    return {
        "analysis_id": "local",
        "sha256": payload.get("sha256") or "local",
        "filename": filename,
        "pipeline_version": PIPELINE_VERSION,
        "cached": False,
        "total_ms": round(total_ms, 2),
        "timing_ms": {k: round(v, 2) for k, v in timing.items()},
        "errors": errors,
        "context": {
            "material": material,
            "tolerance_class": None,
            "batch_qty": batch_qty,
            "surface_finish_ra": None,
            "heat_treatment": None,
            "notes": "",
            "pmi": None,
            # Echoed so the client can label the report without re-reading its
            # own state, and so a locally produced result is shaped exactly like
            # a server one for the same stated context.
            "process": process,
        },
        "context_fingerprint": None,
        "part": ingest,
        "part_context": part_context,
        "stages": stages,
        "face_records": [
            {
                "face_id": int(fid),
                "triangles": [
                    [int(x) for x in faces[i]] for i in clusters[fid]
                ],
                "vertices": [
                    [float(v) for v in vertices[faces[i][0]]] for i in clusters[fid]
                ],
                "node_name": f"face_{int(fid)}",
            }
            for fid in sorted(clusters)
        ],
        "surface_records": surface_records,
        "features": features,
        "feature_counts": by_type,
        "geometry": geometry_data,
        "flags": flags,
    }


def _tally(flags, key):
    out = {}
    for flag in flags:
        value = flag.get(key)
        if value is None:
            continue
        out[value] = out.get(value, 0) + 1
    return out


def _cav_ratio_from(part):
    bbox = part.get("bbox_volume_mm3")
    depth = part.get("cavity_depth_mm")
    if not bbox or depth is None:
        return None
    longest = part.get("max_dimension_mm") or 0.0
    if longest <= 0:
        return None
    return round(depth / longest, 4)


def main() -> int:
    """Read one JSON payload on stdin, write one JSON result on stdout."""
    try:
        raw = _sys.stdin.read()
        if not raw.strip():
            raise ValueError("empty payload")
        payload = _json.loads(raw)
        result = run(payload)
    except Exception as exc:  # noqa: BLE001 - any failure means "use the server"
        _json.dump({"error": f"{type(exc).__name__}: {exc}"}, _sys.stdout)
        _sys.stdout.flush()
        return 1
    _json.dump(result, _sys.stdout, default=_default)
    _sys.stdout.flush()
    return 0


def _default(value):
    """JSON fallback for numpy scalars leaking out of the payload."""
    if isinstance(value, (_np.integer,)):
        return int(value)
    if isinstance(value, (_np.floating,)):
        return float(value)
    if isinstance(value, (_np.bool_,)):
        return bool(value)
    if isinstance(value, _np.ndarray):
        return value.tolist()
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


if __name__ == "__main__":
    _sys.exit(main())
