"""
efficiency_core.py — Lógica de eficiencia de trabajo (sin interfaz, solo stdlib).

Responde a: ¿a qué velocidad conviene trabajar con este vehículo + herramienta + campo para
gastar lo mínimo de combustible sin sobrecargar el motor ni pasarse de lo que aguanta el apero?

Lo usa la GUI (efficiency_gui.py); los tests están en test_efficiency_core.py.

Unidades: velocidad km/h, carga motor %, patinaje %, ancho m, consumo L/h.

El código está repartido en ec_base, ec_vivo, ec_historial, ec_config, ec_cosecha y ec_siembra;
este módulo los reexporta todos (también los nombres con _), así que se sigue importando
`import efficiency_core as ec`.
"""
from ec_base import (  # noqa: F401
    SPEED_PROFILES,
    DEFAULT_PROFILE,
    IMPLEMENT_HINTS,
    WORKING_TYPES,
    LOAD_OPT_LO,
    LOAD_OPT_HI,
    LOAD_TARGET,
    LOAD_WARN,
    LOAD_CRIT,
    SLIP_OK,
    SLIP_WARN,
    SLIP_CRIT,
    TEMP_WARN,
    TEMP_CRIT,
    WEAR_WARN,
    WEAR_CRIT,
    DAMAGE_WARN,
    DAMAGE_CRIT,
    SLOPE_WARN,
    SLOPE_CRIT,
    FUEL_WARN,
    FUEL_CRIT,
    MIN_WORK_SPEED,
    WEIGHTS,
    STATUS_ORDER,
    clamp,
    _num,
    resolve_speed_profile,
    score_load,
    score_speed,
    score_slip,
    rpm_fuel_factor,
    score_rpm,
    score_fuel,
    efficiency_score,
    grade,
    area_rate,
    fuel_per_ha,
    SLIP_MIN_SPEED_KMH,
    slip_percent,
    sample_slip,
    GAME_LIMIT_MAX,
    GAME_LIMIT_SOURCE,
    game_speed_limit,
    tool_wear_index,
    speed_cap,
    slope_degrees,
    GRAVITY,
    CLIMB_DEG,
    slope_power_kw,
    slope_share,
    PEDAL_MIN_CORR,
    _pearson,
    pedal_for_speed,
    CARGO_LOADED_PCT,
    CARGO_LOADED_T,
    TRANSPORT_MIN_SPEED,
    cargo_state,
    is_transporting,
    work_mode,
    is_working,
    recommend_speed,
    best_bin,
)
from ec_vivo import (  # noqa: F401
    _level,
    fuel_percent,
    protection_checks,
    build_advice,
    analyze_live,
    SessionAccumulator,
)
from ec_historial import (  # noqa: F401
    BIN_KMH,
    _SESSION_DIR_RE,
    _file_cache,
    _new_bin,
    _new_group,
    _add_bin,
    aggregate_samples,
    _merge_group,
    _finalize,
    load_history,
    merge_final_groups,
    select_history,
    _load_work_stats,
)
from ec_config import (  # noqa: F401
    DEFAULT_DIESEL_PRICE,
    DEFAULT_CONFIG,
    load_config,
    save_config,
    effective_width,
    effective_price,
    FUEL_USAGE_LABELS,
    default_profile_dir,
    read_savegame_info,
    FieldTracker,
)
from ec_cosecha import (  # noqa: F401
    HarvestTracker,
    _harvest_cache,
    aggregate_harvest,
    load_harvest_stats,
    select_harvest_stats,
)
from ec_siembra import (  # noqa: F401
    SowingTracker,
    _sowing_cache,
    aggregate_sowing,
    load_sowing_stats,
    select_sowing_stats,
)
