"""CodeCarbon wrapper tracking energy (Wh), carbon (g CO2e), and water (mL H2O)."""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from ecositing.ecology.grid_context import get_egrid_context
from ecositing.models import CarbonFootprint

LB_TO_KG = 0.45359237
# Conservative fallback active CPU+SoC power draw on modern Apple Silicon laptop (Watts)
FALLBACK_ACTIVE_WATTS = 12.0


@contextmanager
def track_footprint(
    egrid_subregion: str = "SRVC",
    grid_water_liters_per_kwh: float = 2.1,
) -> Iterator[CarbonFootprint]:
    """Context manager measuring compute Wh, g CO2e (CodeCarbon), and estimated mL water."""
    result = CarbonFootprint(
        grid_water_liters_per_kwh=grid_water_liters_per_kwh,
        egrid_subregion=egrid_subregion,
    )
    egrid = get_egrid_context(egrid_subregion)
    start = time.perf_counter()

    tracker = None
    try:
        from codecarbon import OfflineEmissionsTracker

        tracker = OfflineEmissionsTracker(
            country_iso_code="USA",
            project_name="ecositing_audit",
            output_methods=[],
            log_level="error",
            tracking_mode="process",
        )
        tracker.start()
    except Exception:
        tracker = None

    try:
        yield result
    finally:
        duration_s = max(0.01, time.perf_counter() - start)
        energy_kwh = 0.0
        co2_kg = 0.0
        mode = "codecarbon_offline"

        if tracker is not None:
            try:
                emissions = tracker.stop()
                data = getattr(tracker, "final_emissions_data", None)
                if data is not None and getattr(data, "energy_consumed", 0.0):
                    energy_kwh = float(data.energy_consumed)
                if emissions is not None and float(emissions) > 0:
                    co2_kg = float(emissions)
            except Exception:
                mode = "local_power_estimate"

        # If CodeCarbon returned 0 (common on very fast runs or restricted macOS powermetrics),
        # fall back to transparent active-power estimation with regional EPA eGRID intensity.
        if energy_kwh <= 0.0:
            mode = "egrid_power_estimate"
            energy_kwh = (FALLBACK_ACTIVE_WATTS * (duration_s / 3600.0)) / 1000.0

        if co2_kg <= 0.0:
            # Convert eGRID lb CO2/MWh -> kg CO2/kWh
            kg_per_kwh = (egrid.co2_lb_per_mwh * LB_TO_KG) / 1000.0
            co2_kg = energy_kwh * kg_per_kwh

        water_liters = energy_kwh * grid_water_liters_per_kwh

        result.duration_seconds = round(duration_s, 2)
        result.energy_kwh = round(energy_kwh, 9)
        result.energy_wh = round(energy_kwh * 1000.0, 6)
        result.co2_kg = round(co2_kg, 9)
        result.co2_grams = round(co2_kg * 1000.0, 6)
        result.water_liters = round(water_liters, 8)
        result.water_ml = round(water_liters * 1000.0, 5)
        result.tracker_mode = mode
