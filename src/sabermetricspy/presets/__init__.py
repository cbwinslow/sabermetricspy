"""Declarative YAML SourceTranslator and custom YAML metric compiler."""

from __future__ import annotations

import ast
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

import narwhals as nw
import yaml
from narwhals.typing import IntoFrame
from pydantic import BaseModel, ConfigDict, Field

from sabermetricspy.registry import REGISTRY, EvalContext, MetricSpec
from sabermetricspy.schema import safe_div
from sabermetricspy.telemetry import profiled
from sabermetricspy.types.enums import Category, Direction, ImplKind

# Statcast `description` values that are swings when bunt attempts count (foul_bunt, missed_bunt).
_SWING_DESCRIPTIONS_WITH_BUNTS = (
    "swinging_strike",
    "swinging_strike_blocked",
    "foul",
    "foul_tip",
    "foul_bunt",
    "missed_bunt",
    "hit_into_play",
    "hit_into_play_no_out",
    "hit_into_play_score",
)

# Savant's Whiff% counts foul tips as whiffs and bunt attempts as swings (it reproduces Savant's published
# 27.7 / 16.0 / 46.4 for Skubal 2024 four-seam / sinker / changeup; tests/golden/pitch_arsenal.yaml).
_WHIFF_DESCRIPTIONS_SAVANT = (
    "swinging_strike",
    "swinging_strike_blocked",
    "foul_tip",
    "missed_bunt",
)

# Geometric strike zone: a pitch is in the zone when any part of the ball touches the rulebook zone. Plate half-width
# 8.5 in plus ball radius 1.45 in; top and bottom (sz_top, sz_bot, per batter) widened by the same radius.
_BALL_RADIUS_FT = 1.45 / 12
_ZONE_HALF_WIDTH_FT = 8.5 / 12 + _BALL_RADIUS_FT


class BoolToIntRule(BaseModel):
    """Rule converting a boolean/flag column into a 0/1 integer count column."""

    model_config = ConfigDict(frozen=True)

    source_col: str
    target_col: str


class ValueRule(BaseModel):
    """Rule mapping categorical/code values in `source_col` into a 0/1 count in `target_col`."""

    model_config = ConfigDict(frozen=True)

    source_col: str
    values: tuple[Any, ...]
    target_col: str


class RangeRule(BaseModel):
    """Rule mapping a numeric `source_col` within `[min_val, max_val]` into a 0/1 count in `target_col`."""

    model_config = ConfigDict(frozen=True)

    source_col: str
    min_val: float
    max_val: float
    target_col: str


class SourceTranslator(BaseModel):
    """Declarative YAML-backed translator converting any provider dataset into canonical Tier 2 columns."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str = ""
    column_map: dict[str, str] = Field(default_factory=dict)
    constant_rules: dict[str, int | float] = Field(default_factory=dict)
    boolean_to_int_rules: tuple[BoolToIntRule, ...] = ()
    value_rules: tuple[ValueRule, ...] = ()
    range_rules: tuple[RangeRule, ...] = ()

    def transform_nw(
        self, nw_df: nw.DataFrame[Any] | nw.LazyFrame[Any]
    ) -> nw.DataFrame[Any] | nw.LazyFrame[Any]:
        """Apply declarative translation rules to a Narwhals DataFrame or LazyFrame."""
        existing = set(nw_df.columns)
        upper_to_actual = {c.upper(): c for c in existing}

        def _resolve_col(col_name: str) -> str | None:
            if col_name in existing:
                return col_name
            return upper_to_actual.get(col_name.upper())

        exprs: list[nw.Expr] = []
        created_cols: set[str] = set()

        # 1. Direct column mappings (add alias column without destroying raw column)
        for src, dst in self.column_map.items():
            actual = _resolve_col(src)
            if actual is not None and dst not in existing:
                exprs.append(nw.col(actual).alias(dst))
                created_cols.add(dst)

        # 2. Constant rules (e.g. pitches = 1 per pitch row)
        for dst, const_val in self.constant_rules.items():
            if dst not in existing:
                exprs.append(nw.lit(const_val).alias(dst))
                created_cols.add(dst)

        # 3. Boolean-to-integer rules
        for b_rule in self.boolean_to_int_rules:
            actual = _resolve_col(b_rule.source_col)
            if actual is not None:
                exprs.append(nw.col(actual).cast(nw.Int64).alias(b_rule.target_col))
                created_cols.add(b_rule.target_col)

        # 4. Categorical / event-code value rules
        for v_rule in self.value_rules:
            actual = _resolve_col(v_rule.source_col)
            if actual is not None:
                exprs.append(
                    nw.when(nw.col(actual).is_in(list(v_rule.values)))
                    .then(1)
                    .otherwise(0)
                    .alias(v_rule.target_col)
                )
                created_cols.add(v_rule.target_col)

        # 5. Numeric range rules
        for r_rule in self.range_rules:
            actual = _resolve_col(r_rule.source_col)
            if actual is not None:
                c_f = nw.col(actual).cast(nw.Float64)
                cond = (~c_f.is_null()) & (c_f >= r_rule.min_val) & (c_f <= r_rule.max_val)
                exprs.append(nw.when(cond).then(1).otherwise(0).alias(r_rule.target_col))
                created_cols.add(r_rule.target_col)

        if exprs:
            nw_df = nw_df.with_columns(*exprs)

        # When the per-pitch geometry is present, the zone is the geometric one FanGraphs' Statcast plate-discipline
        # rates reproduce (every in-zone count equal on Skubal 2024; the out-of-zone side is one pitch off), not
        # Savant's `zone` cell. Without it, Savant's `zone` field is used.
        geometry = {"plate_x", "plate_z", "sz_top", "sz_bot"}
        if geometry.issubset(set(nw_df.columns)) and "zone_pitches" in created_cols:
            px, pz = nw.col("plate_x").cast(nw.Float64), nw.col("plate_z").cast(nw.Float64)
            top, bot = nw.col("sz_top").cast(nw.Float64), nw.col("sz_bot").cast(nw.Float64)
            tracked = (~px.is_null()) & (~pz.is_null()) & (~top.is_null()) & (~bot.is_null())
            inside = (
                (px.abs() <= _ZONE_HALF_WIDTH_FT)
                & (pz <= top + _BALL_RADIUS_FT)
                & (pz >= bot - _BALL_RADIUS_FT)
            )
            nw_df = nw_df.with_columns(
                nw.when(tracked & inside).then(1).otherwise(0).alias("zone_pitches"),
                nw.when(tracked).then(1).otherwise(0).alias("located_pitches"),
            )

        # 6. Post-translation derived composite columns for play-by-play and pitch-level sources
        cols_now = set(nw_df.columns)
        upper_now = {c.upper(): c for c in cols_now}
        post_exprs: list[nw.Expr] = []

        # Retrosheet destination runs scored & steals/CS
        dest_cols = [
            upper_now[k]
            for k in ("BAT_DEST_ID", "RUN1_DEST_ID", "RUN2_DEST_ID", "RUN3_DEST_ID")
            if k in upper_now
        ]
        if dest_cols and "r" not in cols_now:
            runs_expr = nw.lit(0)
            for dc in dest_cols:
                runs_expr = runs_expr + nw.when(nw.col(dc) >= 4).then(1).otherwise(0)
            post_exprs.append(runs_expr.alias("r"))
            post_exprs.append(runs_expr.alias("runs_on_play"))

        sb_cols = [upper_now[f"RUN{i}_SB_FL"] for i in (1, 2, 3) if f"RUN{i}_SB_FL" in upper_now]
        if sb_cols and "sb" not in cols_now:
            sb_expr = nw.lit(0)
            for sc in sb_cols:
                sb_expr = sb_expr + nw.col(sc).cast(nw.Int64)
            post_exprs.append(sb_expr.alias("sb"))

        cs_cols = [upper_now[f"RUN{i}_CS_FL"] for i in (1, 2, 3) if f"RUN{i}_CS_FL" in upper_now]
        if cs_cols and "cs" not in cols_now:
            cs_expr = nw.lit(0)
            for cc in cs_cols:
                cs_expr = cs_expr + nw.col(cc).cast(nw.Int64)
            post_exprs.append(cs_expr.alias("cs"))

        if {"OUTS_CT", "BASE1_RUN_ID", "BASE2_RUN_ID", "BASE3_RUN_ID"}.issubset(upper_now):
            post_exprs.extend(
                [
                    nw.col(upper_now["OUTS_CT"]).cast(nw.Int64).alias("outs_before"),
                    (
                        (~nw.col(upper_now["BASE1_RUN_ID"]).is_null())
                        & (nw.col(upper_now["BASE1_RUN_ID"]) != "")
                    ).alias("on_1b"),
                    (
                        (~nw.col(upper_now["BASE2_RUN_ID"]).is_null())
                        & (nw.col(upper_now["BASE2_RUN_ID"]) != "")
                    ).alias("on_2b"),
                    (
                        (~nw.col(upper_now["BASE3_RUN_ID"]).is_null())
                        & (nw.col(upper_now["BASE3_RUN_ID"]) != "")
                    ).alias("on_3b"),
                ]
            )

        # Statcast zone/swing/contact/barrel composites
        if {"pitches", "zone_pitches", "swings", "whiffs"}.issubset(cols_now):
            is_z = nw.col("zone_pitches") == 1
            # A pitch without a tracked location is neither in nor out of the zone.
            has_loc = "located_pitches" in cols_now
            is_out = (nw.col("located_pitches") == 1) & ~is_z if has_loc else ~is_z
            is_sw = nw.col("swings") == 1
            is_ct = is_sw & (nw.col("whiffs") == 0)
            out_pitches = (
                nw.col("located_pitches") - nw.col("zone_pitches")
                if has_loc
                else nw.col("pitches") - nw.col("zone_pitches")
            )
            post_exprs.extend(
                [
                    out_pitches.alias("out_zone_pitches"),
                    (nw.col("swings") - nw.col("whiffs")).alias("contacts"),
                    nw.when(is_z & is_sw).then(1).otherwise(0).alias("zone_swings"),
                    nw.when(is_out & is_sw).then(1).otherwise(0).alias("out_zone_swings"),
                    nw.when(is_z & is_ct).then(1).otherwise(0).alias("zone_contacts"),
                    nw.when(is_out & is_ct).then(1).otherwise(0).alias("out_zone_contacts"),
                ]
            )

        # Swings that count bunt attempts, as Baseball-Reference's first-pitch split and Savant's Meatball Swing% do.
        # The plate-discipline swings above exclude bunts, as FanGraphs does.
        if "description" in cols_now:
            swing_with_bunts = nw.col("description").is_in(list(_SWING_DESCRIPTIONS_WITH_BUNTS))
            if "swings_savant" not in cols_now:
                post_exprs.extend(
                    [
                        nw.when(swing_with_bunts).then(1).otherwise(0).alias("swings_savant"),
                        nw.when(nw.col("description").is_in(list(_WHIFF_DESCRIPTIONS_SAVANT)))
                        .then(1)
                        .otherwise(0)
                        .alias("whiffs_savant"),
                    ]
                )
            if {"balls", "strikes"}.issubset(cols_now) and "first_pitch_swings" not in cols_now:
                first_pitch = (nw.col("balls").cast(nw.Int64) == 0) & (
                    nw.col("strikes").cast(nw.Int64) == 0
                )
                post_exprs.append(
                    nw.when(first_pitch & swing_with_bunts)
                    .then(1)
                    .otherwise(0)
                    .alias("first_pitch_swings")
                )
            if "meatball_pitches" in created_cols and "meatball_swings" not in cols_now:
                post_exprs.append(
                    nw.when((nw.col("meatball_pitches") == 1) & swing_with_bunts)
                    .then(1)
                    .otherwise(0)
                    .alias("meatball_swings")
                )

        if "launch_speed" in cols_now:
            ls = nw.col("launch_speed").cast(nw.Float64)
            # Statcast also tracks exit velocity on foul balls; contact-quality metrics are defined on
            # batted-ball events (balls in play) only.
            in_play = nw.col("bbe") == 1 if "bbe" in created_cols else None
            has_ls = ~ls.is_null() if in_play is None else (~ls.is_null()) & in_play
            if in_play is not None:
                for rule_col in ("hard_hit_bbe", "sweet_spot_bbe"):
                    if rule_col in created_cols:
                        post_exprs.append(
                            nw.when(in_play & (nw.col(rule_col) == 1))
                            .then(1)
                            .otherwise(0)
                            .alias(rule_col)
                        )
            post_exprs.extend(
                [
                    nw.when(has_ls).then(ls).otherwise(0.0).alias("ev_sum"),
                    nw.when(has_ls).then(1).otherwise(0).alias("ev_count"),
                ]
            )
            if "launch_speed_angle" in cols_now and "barrels" not in cols_now:
                # Statcast labels barrels itself (launch_speed_angle == 6); its zone table is not published numerically.
                lsa = nw.col("launch_speed_angle").cast(nw.Float64)
                post_exprs.append(
                    nw.when(has_ls & (lsa == 6.0)).then(1).otherwise(0).alias("barrels")
                )

        # Statcast expected stats (xBA, xSLG, xwOBA) additive sums
        if "estimated_ba_using_speedangle" in cols_now and "xba_sum" not in cols_now:
            xba_c = nw.col("estimated_ba_using_speedangle").cast(nw.Float64)
            post_exprs.append(nw.when(~xba_c.is_null()).then(xba_c).otherwise(0.0).alias("xba_sum"))
        if "estimated_slg_using_speedangle" in cols_now and "xslg_sum" not in cols_now:
            xslg_c = nw.col("estimated_slg_using_speedangle").cast(nw.Float64)
            post_exprs.append(
                nw.when(~xslg_c.is_null()).then(xslg_c).otherwise(0.0).alias("xslg_sum")
            )
        if "estimated_woba_using_speedangle" in cols_now and "xwoba_sum" not in cols_now:
            xw_c = nw.col("estimated_woba_using_speedangle").cast(nw.Float64)
            has_xw = ~xw_c.is_null()
            post_exprs.extend(
                [
                    nw.when(has_xw).then(xw_c).otherwise(0.0).alias("xwoba_sum"),
                    nw.when(has_xw).then(1).otherwise(0).alias("xwoba_count"),
                ]
            )

        # Pitch-tracking kinematics & physics (velocity, spin, extension, IVB, HB, effective speed, VAA)
        if "release_speed" in cols_now and "velo_sum" not in cols_now:
            v0 = nw.col("release_speed").cast(nw.Float64)
            has_v0 = ~v0.is_null()
            post_exprs.extend(
                [
                    nw.when(has_v0).then(v0).otherwise(0.0).alias("velo_sum"),
                    nw.when(has_v0).then(1).otherwise(0).alias("velo_count"),
                ]
            )
        if "release_spin_rate" in cols_now and "spin_sum" not in cols_now:
            sp_c = nw.col("release_spin_rate").cast(nw.Float64)
            has_sp = ~sp_c.is_null()
            post_exprs.extend(
                [
                    nw.when(has_sp).then(sp_c).otherwise(0.0).alias("spin_sum"),
                    nw.when(has_sp).then(1).otherwise(0).alias("spin_count"),
                ]
            )
        if "release_extension" in cols_now and "ext_sum" not in cols_now:
            ext_c = nw.col("release_extension").cast(nw.Float64)
            has_ext = ~ext_c.is_null()
            post_exprs.extend(
                [
                    nw.when(has_ext).then(ext_c).otherwise(0.0).alias("ext_sum"),
                    nw.when(has_ext).then(1).otherwise(0).alias("ext_count"),
                ]
            )
        if {"pfx_x", "pfx_z"}.issubset(cols_now) and "ivb_sum" not in cols_now:
            px = nw.col("pfx_x").cast(nw.Float64)
            pz = nw.col("pfx_z").cast(nw.Float64)
            has_brk = (~px.is_null()) & (~pz.is_null())
            post_exprs.extend(
                [
                    nw.when(has_brk).then(pz * 12.0).otherwise(0.0).alias("ivb_sum"),
                    nw.when(has_brk).then(px * 12.0).otherwise(0.0).alias("hb_sum"),
                    nw.when(has_brk).then(1).otherwise(0).alias("break_count"),
                ]
            )
        if "effective_speed" in cols_now and "eff_velo_sum" not in cols_now:
            ev_c = nw.col("effective_speed").cast(nw.Float64)
            has_ev = ~ev_c.is_null()
            post_exprs.extend(
                [
                    nw.when(has_ev).then(ev_c).otherwise(0.0).alias("eff_velo_sum"),
                    nw.when(has_ev).then(1).otherwise(0).alias("eff_velo_count"),
                ]
            )
        # Approach angles are built after the other columns, because the arctangent needs intermediate steps.
        angles: dict[str, tuple[str, str]] = {}
        if {"vy0", "vz0", "ay", "az"}.issubset(cols_now) and "vaa_sum" not in cols_now:
            angles["vaa"] = ("vz0", "az")
        if {"vx0", "vy0", "ax", "ay"}.issubset(cols_now) and "haa_sum" not in cols_now:
            # Chamberlain (2023): HAA = -arctan(vx_f / vy_f).
            angles["haa"] = ("vx0", "ax")

        if post_exprs:
            nw_df = nw_df.with_columns(*post_exprs)

        for name, (v0_col, a_col) in angles.items():
            nw_df = _with_approach_angle(nw_df, name, v0_col, a_col)

        # Derive PA if ab and bb exist and pa is still missing
        cols_final = set(nw_df.columns)
        if "pa" not in cols_final and {"ab", "bb"}.issubset(cols_final):
            pa_e = nw.col("ab") + nw.col("bb")
            for opt_c in ("hbp", "sf", "sh", "ci"):
                if opt_c in cols_final:
                    pa_e = pa_e + nw.col(opt_c)
            nw_df = nw_df.with_columns(pa_e.alias("pa"))

        return nw_df

    @profiled(category="translator")
    def transform(self, df: IntoFrame) -> Any:
        """Transform any native DataFrame (Polars, DuckDB, PyArrow, pandas) using this YAML translator."""
        nw_df = nw.from_native(df)
        out_nw = self.transform_nw(nw_df)
        return nw.to_native(out_nw)


# Times the argument is halved before the series; four leaves |t| <= tan(90/16 degrees) = 0.0985 for any input.
_ATAN_HALVINGS = 4


def _with_approach_angle(nw_df: Any, name: str, v0_col: str, a_col: str) -> Any:
    """Attach `<name>_sum` (degrees) and `<name>_count` for the angle at the front of the plate.

    From y0 = 50 ft to y = 17/12 ft (nine-parameter flight): vy_f = -sqrt(vy0^2 - 2 ay dy), t = (vy_f - vy0) / ay and
    angle = arctan((v0 + a t) / -vy_f). narwhals has no arctangent, so the argument is reduced with the identity
    arctan(u) = 2 arctan(u / (1 + sqrt(1 + u^2))) and a fifth-order series is applied to the small remainder; the error
    is below 0.00002 degrees at any angle. Each step is its own column so the expression does not grow exponentially.
    A row with a missing vector, ay = 0 or a ball that never reaches the plate is not counted.
    """
    vy0, ay = nw.col("vy0").cast(nw.Float64), nw.col("ay").cast(nw.Float64)
    v0, a = nw.col(v0_col).cast(nw.Float64), nw.col(a_col).cast(nw.Float64)
    radicand = vy0 * vy0 - 97.166 * ay
    solvable = (
        ~vy0.is_null()
        & ~ay.is_null()
        & ~v0.is_null()
        & ~a.is_null()
        & (ay != 0.0)
        & (radicand > 0.0)
    )
    vy_f = -(radicand**0.5)
    v_f = v0 + a * safe_div(vy_f - vy0, ay)
    tmp = f"_{name}_u"
    nw_df = nw_df.with_columns(
        nw.when(solvable).then(safe_div(v_f, -vy_f)).otherwise(0.0).alias(tmp)
    )
    u = nw.col(tmp)
    for _ in range(_ATAN_HALVINGS):
        nw_df = nw_df.with_columns((u / (1.0 + (1.0 + u * u) ** 0.5)).alias(tmp))
    series = u - (u**3.0) / 3.0 + (u**5.0) / 5.0
    degrees = series * (2.0**_ATAN_HALVINGS * 57.29577951308232)
    return nw_df.with_columns(
        nw.when(solvable).then(degrees).otherwise(0.0).alias(f"{name}_sum"),
        nw.when(solvable).then(1).otherwise(0).alias(f"{name}_count"),
    ).drop(tmp)


@lru_cache(maxsize=1)
def _load_bundled_translators() -> dict[str, SourceTranslator]:
    pkg_files = resources.files("sabermetricspy")
    yaml_path = pkg_files.joinpath("data/presets/sources.yaml")
    raw: dict[str, Any] = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    presets_raw: dict[str, Any] = raw.get("presets", {})
    return {
        k.lower(): SourceTranslator.model_validate({"name": k, **v}) for k, v in presets_raw.items()
    }


SOURCE_TRANSLATOR_REGISTRY: dict[str, SourceTranslator] = dict(_load_bundled_translators())


def register_source_translator(translator: SourceTranslator) -> None:
    """Register a custom SourceTranslator into the preset registry at runtime."""
    SOURCE_TRANSLATOR_REGISTRY[translator.name.lower()] = translator


def load_source_translator_yaml(path_or_yaml: str | Path) -> list[SourceTranslator]:
    """Load and register one or more declarative SourceTranslators from a YAML file or YAML string."""
    if isinstance(path_or_yaml, Path):
        text = path_or_yaml.read_text(encoding="utf-8")
    elif "\n" not in path_or_yaml and Path(path_or_yaml).exists():
        text = Path(path_or_yaml).read_text(encoding="utf-8")
    else:
        text = path_or_yaml

    raw: dict[str, Any] = yaml.safe_load(text)
    presets_block = raw.get("presets", raw)
    loaded: list[SourceTranslator] = []
    if "name" in presets_block and isinstance(presets_block["name"], str):
        tr = SourceTranslator.model_validate(presets_block)
        register_source_translator(tr)
        loaded.append(tr)
    else:
        for k, v in presets_block.items():
            tr = SourceTranslator.model_validate({"name": k, **v})
            register_source_translator(tr)
            loaded.append(tr)
    return loaded


def get_source_translator(name_or_path: str | Path | SourceTranslator) -> SourceTranslator:
    """Resolve a built-in preset name ('retrosheetpy_events', 'statcast', 'lahman_batting'), YAML path, or SourceTranslator."""
    if isinstance(name_or_path, SourceTranslator):
        return name_or_path
    if isinstance(name_or_path, Path) or "\n" in name_or_path or Path(name_or_path).exists():
        loaded = load_source_translator_yaml(name_or_path)
        return loaded[0]
    key = str(name_or_path).strip().lower()
    if key in SOURCE_TRANSLATOR_REGISTRY:
        return SOURCE_TRANSLATOR_REGISTRY[key]
    raise KeyError(
        f"Unknown source preset {name_or_path!r}. Available presets: {sorted(SOURCE_TRANSLATOR_REGISTRY.keys())}"
    )


def prepare_retrosheet_events(df: IntoFrame) -> Any:
    """Convert a `retrosheetpy` play-by-play `events` table using the declarative `retrosheetpy_events` YAML translator."""
    return get_source_translator("retrosheetpy_events").transform(df)


def prepare_statcast_pitches(df: IntoFrame) -> Any:
    """Convert a Baseball Savant Statcast table using the declarative `statcast` YAML translator."""
    return get_source_translator("statcast").transform(df)


def _compile_arithmetic_ast(node: ast.AST) -> nw.Expr:
    """Safely compile a restricted arithmetic AST into a Narwhals expression."""
    if isinstance(node, ast.Expression):
        return _compile_arithmetic_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return nw.lit(float(node.value))
    if isinstance(node, ast.Name):
        return nw.col(node.id.lower())
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_compile_arithmetic_ast(node.operand)
    if isinstance(node, ast.BinOp):
        left = _compile_arithmetic_ast(node.left)
        right = _compile_arithmetic_ast(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return safe_div(left, right)
        if isinstance(node.op, ast.Pow):
            return left**right
    raise ValueError(f"Unsupported expression syntax in YAML metric formula: {ast.dump(node)}")


def load_custom_metrics_yaml(
    path_or_yaml: str | Path, *, overwrite: bool = True
) -> list[MetricSpec]:
    """Load and register custom user-defined metrics from a YAML file or YAML string.

    Each metric entry in `metrics:` compiles its `formula` arithmetic expression directly
    into a zero-denominator-safe Narwhals vectorized expression.
    """
    if isinstance(path_or_yaml, Path):
        text = path_or_yaml.read_text(encoding="utf-8")
    elif "\n" not in path_or_yaml and Path(path_or_yaml).exists():
        text = Path(path_or_yaml).read_text(encoding="utf-8")
    else:
        text = path_or_yaml
    raw: dict[str, Any] = yaml.safe_load(text)
    metrics_list: list[dict[str, Any]] = raw.get("metrics", [])
    registered_specs: list[MetricSpec] = []

    for item in metrics_list:
        formula_str = str(item["formula"])
        tree = ast.parse(formula_str, mode="eval")
        compiled_expr = _compile_arithmetic_ast(tree)

        spec = MetricSpec(
            metric=str(item["name"]).lower(),
            display_name=str(item.get("display_name", item["name"])),
            category=Category(str(item.get("category", "batting")).lower()),
            kind=ImplKind(str(item.get("kind", "deterministic")).lower()),
            required_columns=tuple(str(c).lower() for c in item.get("required_columns", ())),
            optional_columns=tuple(str(c).lower() for c in item.get("optional_columns", ())),
            requires=tuple(str(r).lower() for r in item.get("requires", ())),
            direction=Direction(str(item.get("direction", "higher_is_better")).lower()),
            formula_latex=str(item.get("formula_latex", formula_str)),
            citation=str(item.get("citation", "Custom YAML Metric")),
            description=str(item.get("description", "")),
        )

        def _make_builder(expr: nw.Expr) -> Any:
            def _builder(ctx: EvalContext) -> nw.Expr:
                return expr

            return _builder

        REGISTRY.register(spec, _make_builder(compiled_expr), overwrite=overwrite)
        registered_specs.append(spec)

    return registered_specs
