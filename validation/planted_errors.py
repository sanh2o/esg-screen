#!/usr/bin/env python3
"""Planted-error validation suite for ESG-Screen (180 TP + 180 TN, seed=42).

Asserts TPR >= 0.95 and FPR == 0.00 across all 6 deterministic T1 detectors.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import Callable

_MAIN_DIR = Path(__file__).resolve().parent.parent
_SRC_DIR = _MAIN_DIR / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from detectors import (
    denom_scale,
    energy_arith,
    ghg_physics,
    scale_unit,
    vintage_drift,
    waste_mass,
    water_mass,
)
from xbrl_parser import parse_xbrl_bytes


def build_brsr_xml(
    *,
    turnover: float = 10_000_000_000.0,
    ren_elec: float = 10_000.0,
    ren_fuel: float = 2_000.0,
    ren_other: float = 1_000.0,
    ren_total: float | None = None,
    non_ren_elec: float = 40_000.0,
    non_ren_fuel: float = 15_000.0,
    non_ren_other: float = 5_000.0,
    non_ren_total: float | None = None,
    energy_total: float | None = None,
    energy_int: float | None = None,
    energy_ppp: float | None = None,
    wd_surface: float = 50_000.0,
    wd_ground: float = 20_000.0,
    wd_third: float = 30_000.0,
    wd_total: float | None = None,
    water_cons: float = 80_000.0,
    water_dis: float = 20_000.0,
    water_int: float | None = None,
    water_ppp: float | None = None,
    waste_plastic: float = 100.0,
    waste_ewaste: float = 20.0,
    waste_other_nonhaz: float = 880.0,
    waste_total: float | None = None,
    waste_recycled: float = 600.0,
    waste_reused: float = 100.0,
    waste_other_rec: float = 50.0,
    waste_rec_total: float | None = None,
    waste_incin: float = 50.0,
    waste_landfill: float = 150.0,
    waste_other_disp: float = 50.0,
    waste_disp_total: float | None = None,
    waste_int: float | None = None,
    waste_ppp: float | None = None,
    scope1: float = 1_500.0,
    scope2: float = 6_000.0,
    scope3: float = 25_000.0,
    s12_int: float | None = None,
    s12_ppp: float | None = None,
    s3_int: float | None = None,
    pct_export: float = 0.25,
    pct_return: float = 0.90,
    assurance: str = "Reasonable",
    ppp_factor: float = 20.4,
    py_energy_total: float | None = None,
    py_water_cons: float | None = None,
    py_waste_total: float | None = None,
    py_scope1: float | None = None,
    py_scope2: float | None = None,
    py_turnover: float | None = None,
) -> bytes:
    ren_total = (ren_elec + ren_fuel + ren_other) if ren_total is None else ren_total
    non_ren_total = (non_ren_elec + non_ren_fuel + non_ren_other) if non_ren_total is None else non_ren_total
    energy_total = (ren_total + non_ren_total) if energy_total is None else energy_total
    energy_int = (energy_total / turnover) if energy_int is None else energy_int
    energy_ppp = (energy_int * ppp_factor) if energy_ppp is None else energy_ppp

    wd_total = (wd_surface + wd_ground + wd_third) if wd_total is None else wd_total
    water_int = (water_cons / turnover) if water_int is None else water_int
    water_ppp = (water_int * ppp_factor) if water_ppp is None else water_ppp

    waste_total = (waste_plastic + waste_ewaste + waste_other_nonhaz) if waste_total is None else waste_total
    waste_rec_total = (waste_recycled + waste_reused + waste_other_rec) if waste_rec_total is None else waste_rec_total
    waste_disp_total = (waste_incin + waste_landfill + waste_other_disp) if waste_disp_total is None else waste_disp_total
    waste_int = (waste_total / turnover) if waste_int is None else waste_int
    waste_ppp = (waste_int * ppp_factor) if waste_ppp is None else waste_ppp

    s12_int = ((scope1 + scope2) / turnover) if s12_int is None else s12_int
    s12_ppp = (s12_int * ppp_factor) if s12_ppp is None else s12_ppp
    s3_int = (scope3 / turnover) if s3_int is None else s3_int

    py_energy_total = energy_total if py_energy_total is None else py_energy_total
    py_water_cons = water_cons if py_water_cons is None else py_water_cons
    py_waste_total = waste_total if py_waste_total is None else py_waste_total
    py_scope1 = scope1 if py_scope1 is None else py_scope1
    py_scope2 = scope2 if py_scope2 is None else py_scope2
    py_turnover = turnover if py_turnover is None else py_turnover

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
            xmlns:in-capmkt="https://www.sebi.gov.in/xbrl/in-capmkt">
  <xbrli:context id="DCYMain">
    <xbrli:entity><xbrli:identifier scheme="http://www.sebi.gov.in">SYNTH001</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:startDate>2025-04-01</xbrli:startDate><xbrli:endDate>2026-03-31</xbrli:endDate></xbrli:period>
  </xbrli:context>
  <xbrli:context id="DPYMain">
    <xbrli:entity><xbrli:identifier scheme="http://www.sebi.gov.in">SYNTH001</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:startDate>2024-04-01</xbrli:startDate><xbrli:endDate>2025-03-31</xbrli:endDate></xbrli:period>
  </xbrli:context>
  <xbrli:unit id="INR"><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unit>
  <xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>
  <xbrli:unit id="Gigajoule"><xbrli:measure>Non-SI:GJ</xbrli:measure></xbrli:unit>
  <xbrli:unit id="Kiloliters"><xbrli:measure>in-capmkt-types:kl</xbrli:measure></xbrli:unit>
  <xbrli:unit id="Tonne"><xbrli:measure>Non-SI:t</xbrli:measure></xbrli:unit>
  <xbrli:unit id="MtCO2e"><xbrli:measure>Non-SI:MtCO2e</xbrli:measure></xbrli:unit>
  <xbrli:unit id="GigajoulePerINR"><xbrli:measure>Non-SI:GJ</xbrli:measure></xbrli:unit>
  <xbrli:unit id="KilolitersPerINR"><xbrli:measure>in-capmkt-types:kl</xbrli:measure></xbrli:unit>
  <xbrli:unit id="TonnePerINR"><xbrli:measure>Non-SI:t</xbrli:measure></xbrli:unit>
  <xbrli:unit id="MtCO2ePerINR"><xbrli:measure>Non-SI:MtCO2e</xbrli:measure></xbrli:unit>

  <in-capmkt:AssuranceSubTypeForDetailsOfTotalEnergyConsumptionInJoulesOrMultiplesAndEnergyIntensity contextRef="DCYMain">{assurance}</in-capmkt:AssuranceSubTypeForDetailsOfTotalEnergyConsumptionInJoulesOrMultiplesAndEnergyIntensity>
  <in-capmkt:Turnover contextRef="DCYMain" unitRef="INR" decimals="0">{turnover:.2f}</in-capmkt:Turnover>
  <in-capmkt:TotalElectricityConsumptionFromRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{ren_elec:.4f}</in-capmkt:TotalElectricityConsumptionFromRenewableSources>
  <in-capmkt:TotalFuelConsumptionFromRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{ren_fuel:.4f}</in-capmkt:TotalFuelConsumptionFromRenewableSources>
  <in-capmkt:EnergyConsumptionThroughOtherSourcesFromRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{ren_other:.4f}</in-capmkt:EnergyConsumptionThroughOtherSourcesFromRenewableSources>
  <in-capmkt:TotalEnergyConsumedFromRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{ren_total:.4f}</in-capmkt:TotalEnergyConsumedFromRenewableSources>
  <in-capmkt:TotalElectricityConsumptionFromNonRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{non_ren_elec:.4f}</in-capmkt:TotalElectricityConsumptionFromNonRenewableSources>
  <in-capmkt:TotalFuelConsumptionFromNonRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{non_ren_fuel:.4f}</in-capmkt:TotalFuelConsumptionFromNonRenewableSources>
  <in-capmkt:EnergyConsumptionThroughOtherSourcesFromNonRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{non_ren_other:.4f}</in-capmkt:EnergyConsumptionThroughOtherSourcesFromNonRenewableSources>
  <in-capmkt:TotalEnergyConsumedFromNonRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{non_ren_total:.4f}</in-capmkt:TotalEnergyConsumedFromNonRenewableSources>
  <in-capmkt:TotalEnergyConsumedFromRenewableAndNonRenewableSources contextRef="DCYMain" unitRef="Gigajoule" decimals="INF">{energy_total:.4f}</in-capmkt:TotalEnergyConsumedFromRenewableAndNonRenewableSources>
  <in-capmkt:EnergyIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="GigajoulePerINR" decimals="INF">{energy_int:.12g}</in-capmkt:EnergyIntensityPerRupeeOfTurnover>
  <in-capmkt:EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity contextRef="DCYMain" unitRef="GigajoulePerINR" decimals="INF">{energy_ppp:.12g}</in-capmkt:EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity>

  <in-capmkt:WaterWithdrawalFromSurfaceWater contextRef="DCYMain" unitRef="Kiloliters" decimals="INF">{wd_surface:.4f}</in-capmkt:WaterWithdrawalFromSurfaceWater>
  <in-capmkt:WaterWithdrawalFromGroundWater contextRef="DCYMain" unitRef="Kiloliters" decimals="INF">{wd_ground:.4f}</in-capmkt:WaterWithdrawalFromGroundWater>
  <in-capmkt:WaterWithdrawalFromThirdPartyWater contextRef="DCYMain" unitRef="Kiloliters" decimals="INF">{wd_third:.4f}</in-capmkt:WaterWithdrawalFromThirdPartyWater>
  <in-capmkt:TotalVolumeOfWaterWithdrawal contextRef="DCYMain" unitRef="Kiloliters" decimals="INF">{wd_total:.4f}</in-capmkt:TotalVolumeOfWaterWithdrawal>
  <in-capmkt:TotalVolumeOfWaterConsumption contextRef="DCYMain" unitRef="Kiloliters" decimals="INF">{water_cons:.4f}</in-capmkt:TotalVolumeOfWaterConsumption>
  <in-capmkt:TotalWaterDischargedInKilolitres contextRef="DCYMain" unitRef="Kiloliters" decimals="INF">{water_dis:.4f}</in-capmkt:TotalWaterDischargedInKilolitres>
  <in-capmkt:WaterIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="KilolitersPerINR" decimals="INF">{water_int:.12g}</in-capmkt:WaterIntensityPerRupeeOfTurnover>
  <in-capmkt:WaterIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity contextRef="DCYMain" unitRef="KilolitersPerINR" decimals="INF">{water_ppp:.12g}</in-capmkt:WaterIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity>

  <in-capmkt:PlasticWaste contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_plastic:.4f}</in-capmkt:PlasticWaste>
  <in-capmkt:EWaste contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_ewaste:.4f}</in-capmkt:EWaste>
  <in-capmkt:OtherNonHazardousWaste contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_other_nonhaz:.4f}</in-capmkt:OtherNonHazardousWaste>
  <in-capmkt:TotalWasteGenerated contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_total:.4f}</in-capmkt:TotalWasteGenerated>
  <in-capmkt:WasteRecoveredThroughRecycled contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_recycled:.4f}</in-capmkt:WasteRecoveredThroughRecycled>
  <in-capmkt:WasteRecoveredThroughReUsed contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_reused:.4f}</in-capmkt:WasteRecoveredThroughReUsed>
  <in-capmkt:WasteRecoveredThroughOtherRecoveryOperations contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_other_rec:.4f}</in-capmkt:WasteRecoveredThroughOtherRecoveryOperations>
  <in-capmkt:TotalWasteRecovered contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_rec_total:.4f}</in-capmkt:TotalWasteRecovered>
  <in-capmkt:WasteDisposedByIncineration contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_incin:.4f}</in-capmkt:WasteDisposedByIncineration>
  <in-capmkt:WasteDisposedByLandfilling contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_landfill:.4f}</in-capmkt:WasteDisposedByLandfilling>
  <in-capmkt:WasteDisposedByOtherDisposalOperations contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_other_disp:.4f}</in-capmkt:WasteDisposedByOtherDisposalOperations>
  <in-capmkt:TotalWasteDisposed contextRef="DCYMain" unitRef="Tonne" decimals="INF">{waste_disp_total:.4f}</in-capmkt:TotalWasteDisposed>
  <in-capmkt:WasteIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="TonnePerINR" decimals="INF">{waste_int:.12g}</in-capmkt:WasteIntensityPerRupeeOfTurnover>
  <in-capmkt:WasteIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity contextRef="DCYMain" unitRef="TonnePerINR" decimals="INF">{waste_ppp:.12g}</in-capmkt:WasteIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity>

  <in-capmkt:TotalScope1Emissions contextRef="DCYMain" unitRef="MtCO2e" decimals="INF">{scope1:.4f}</in-capmkt:TotalScope1Emissions>
  <in-capmkt:TotalScope2Emissions contextRef="DCYMain" unitRef="MtCO2e" decimals="INF">{scope2:.4f}</in-capmkt:TotalScope2Emissions>
  <in-capmkt:TotalScope3Emissions contextRef="DCYMain" unitRef="MtCO2e" decimals="INF">{scope3:.4f}</in-capmkt:TotalScope3Emissions>
  <in-capmkt:TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="MtCO2ePerINR" decimals="INF">{s12_int:.12g}</in-capmkt:TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover>
  <in-capmkt:TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnoverAdjustedForPurchasingPowerParity contextRef="DCYMain" unitRef="MtCO2ePerINR" decimals="INF">{s12_ppp:.12g}</in-capmkt:TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnoverAdjustedForPurchasingPowerParity>
  <in-capmkt:TotalScope3EmissionsPerRupeeOfTurnover contextRef="DCYMain" unitRef="MtCO2ePerINR" decimals="INF">{s3_int:.12g}</in-capmkt:TotalScope3EmissionsPerRupeeOfTurnover>

  <in-capmkt:PercentageOfContributionOfExportsInTheTotalTurnoverOfTheEntity contextRef="DCYMain" unitRef="pure" decimals="INF">{pct_export:.4f}</in-capmkt:PercentageOfContributionOfExportsInTheTotalTurnoverOfTheEntity>
  <in-capmkt:ReturnToWorkRatePermanentEmployeesThatTookParentalLeave contextRef="DCYMain" unitRef="pure" decimals="INF">{pct_return:.4f}</in-capmkt:ReturnToWorkRatePermanentEmployeesThatTookParentalLeave>

  <in-capmkt:Turnover contextRef="DPYMain" unitRef="INR" decimals="0">{py_turnover:.2f}</in-capmkt:Turnover>
  <in-capmkt:TotalEnergyConsumedFromRenewableAndNonRenewableSources contextRef="DPYMain" unitRef="Gigajoule" decimals="INF">{py_energy_total:.4f}</in-capmkt:TotalEnergyConsumedFromRenewableAndNonRenewableSources>
  <in-capmkt:TotalVolumeOfWaterConsumption contextRef="DPYMain" unitRef="Kiloliters" decimals="INF">{py_water_cons:.4f}</in-capmkt:TotalVolumeOfWaterConsumption>
  <in-capmkt:TotalWasteGenerated contextRef="DPYMain" unitRef="Tonne" decimals="INF">{py_waste_total:.4f}</in-capmkt:TotalWasteGenerated>
  <in-capmkt:TotalScope1Emissions contextRef="DPYMain" unitRef="MtCO2e" decimals="INF">{py_scope1:.4f}</in-capmkt:TotalScope1Emissions>
  <in-capmkt:TotalScope2Emissions contextRef="DPYMain" unitRef="MtCO2e" decimals="INF">{py_scope2:.4f}</in-capmkt:TotalScope2Emissions>
</xbrli:xbrl>
"""
    return xml.encode("utf-8")


def run_benchmark(seed: int = 42, n_per_class: int = 30) -> dict[str, dict[str, float]]:
    rng = random.Random(seed)
    results: dict[str, dict[str, float]] = {}

    def eval_single(det_id: str, fn: Callable, tp_kw_fn, tn_kw_fn) -> None:
        tp = fp = 0
        for i in range(n_per_class):
            pf_pos = parse_xbrl_bytes(build_brsr_xml(**tp_kw_fn(rng, i)), doc_key=f"TP:{det_id}:{i}")
            if fn(pf_pos):
                tp += 1
            pf_neg = parse_xbrl_bytes(build_brsr_xml(**tn_kw_fn(rng, i)), doc_key=f"TN:{det_id}:{i}")
            if fn(pf_neg):
                fp += 1
        results[det_id] = {
            "tp": tp,
            "tp_total": n_per_class,
            "fp": fp,
            "tn_total": n_per_class,
            "tpr": tp / n_per_class,
            "fpr": fp / n_per_class,
        }

    # 1. T1-ENERGY-ARITH
    def energy_tp(r, i):
        mode = i % 4
        if mode == 0:
            return {"energy_total": 95_000.0 + r.uniform(100, 5000)}  # wrong total
        if mode == 1:
            return {"ren_total": 25_000.0}  # sub-source mismatch
        if mode == 2:
            return {"energy_int": (73_000.0 / 1e10) * r.choice([10.0, 0.1, 1000.0])}  # intensity slip
        return {"ren_total": -500.0, "ren_elec": -500.0, "energy_total": 59_500.0}  # negative

    def energy_tn(r, i):
        scale = r.uniform(0.5, 5.0)
        re_tot = 0.0 if i % 5 == 0 else 13_000.0 * scale
        re_el = 0.0 if i % 5 == 0 else 10_000.0 * scale
        re_fu = 0.0 if i % 5 == 0 else 2_000.0 * scale
        re_ot = 0.0 if i % 5 == 0 else 1_000.0 * scale
        nr_tot = 60_000.0 * scale
        tot = (re_tot + nr_tot) * (1.0 + r.uniform(-0.008, 0.008))  # legitimate rounding
        return {
            "ren_elec": re_el, "ren_fuel": re_fu, "ren_other": re_ot, "ren_total": re_tot,
            "non_ren_elec": 40_000.0 * scale, "non_ren_fuel": 15_000.0 * scale, "non_ren_other": 5_000.0 * scale,
            "non_ren_total": nr_tot, "energy_total": tot,
        }

    eval_single("T1-ENERGY-ARITH", energy_arith.run, energy_tp, energy_tn)

    # 2. T1-WATER-MASS
    def water_tp(r, i):
        mode = i % 4
        if mode == 0:
            return {"wd_total": 100_000.0, "water_cons": 125_000.0 + r.uniform(0, 10000)}
        if mode == 1:
            return {"wd_total": 100_000.0, "water_dis": 130_000.0}
        if mode == 2:
            return {"wd_total": 150_000.0}  # sub-source mismatch
        return {"water_int": (80_000.0 / 1e10) * r.choice([10.0, 0.01, 1000.0])}

    def water_tn(r, i):
        sc = r.uniform(0.5, 4.0)
        wd = 100_000.0 * sc
        return {
            "wd_surface": 50_000.0 * sc, "wd_ground": 20_000.0 * sc, "wd_third": 30_000.0 * sc,
            "wd_total": wd,
            "water_cons": wd * r.uniform(0.4, 0.99),
            "water_dis": wd * r.uniform(0.0, 0.6),
        }

    eval_single("T1-WATER-MASS", water_mass.run, water_tp, water_tn)

    # 3. T1-WASTE-MASS
    def waste_tp(r, i):
        mode = i % 5
        if mode == 0:
            return {"waste_total": 1_500.0}  # category sum mismatch
        if mode == 1:
            return {"waste_rec_total": 900.0}  # recovered sum mismatch
        if mode == 2:
            return {"waste_disp_total": 450.0}  # disposed sum mismatch
        if mode == 3:
            return {"waste_rec_total": 900.0, "waste_recycled": 750.0, "waste_disp_total": 350.0, "waste_landfill": 250.0}  # mass balance
        return {"waste_int": (1_000.0 / 1e10) * r.choice([10.0, 0.1, 1000.0])}

    def waste_tn(r, i):
        sc = r.uniform(0.5, 3.0)
        gen = 1_000.0 * sc
        rec = 750.0 * sc
        disp = 250.0 * sc if i % 2 == 0 else 150.0 * sc  # valid partial inventory holdback
        return {
            "waste_plastic": 100.0 * sc, "waste_ewaste": 20.0 * sc, "waste_other_nonhaz": 880.0 * sc,
            "waste_total": gen,
            "waste_recycled": 600.0 * sc, "waste_reused": 100.0 * sc, "waste_other_rec": 50.0 * sc,
            "waste_rec_total": rec,
            "waste_incin": 50.0 * sc, "waste_landfill": (disp - 100.0 * sc), "waste_other_disp": 50.0 * sc,
            "waste_disp_total": disp,
        }

    eval_single("T1-WASTE-MASS", waste_mass.run, waste_tp, waste_tn)

    # 4. T1-GHG-PHYSICS
    def ghg_tp(r, i):
        mode = i % 5
        if mode == 0:
            return {"scope1": 250_000.0}  # implied EF > 4 tCO2e/GJ
        if mode == 1:
            return {"scope1": 10.0, "scope2": 20.0}  # implied EF = 0.0005 tCO2e/GJ
        if mode == 2:
            return {"s12_int": (7_500.0 / 1e10) * r.choice([10.0, 0.001])}
        if mode == 3:
            return {"ppp_factor": r.choice([0.05, 84.0, 2040.0])}
        return {"s12_ppp": (7_500.0 / 1e10) * 30.0}  # cross-table PPP mismatch

    def ghg_tn(r, i):
        # Include cement/steel high-process-emission case (EF ~ 0.8 tCO2e/GJ) — must remain clean!
        if i % 5 == 0:
            return {"scope1": 40_000.0, "scope2": 8_000.0, "ppp_factor": 20.7}
        return {"scope1": r.uniform(800, 4000), "scope2": r.uniform(2000, 9000), "ppp_factor": r.uniform(18.0, 25.0)}

    eval_single("T1-GHG-PHYSICS", ghg_physics.run, ghg_tp, ghg_tn)

    # 5. T1-SCALE-UNIT
    def scale_tp(r, i):
        mode = i % 3
        if mode == 0:
            return {"pct_export": r.uniform(0.05, 0.85), "pct_return": r.uniform(50.0, 100.0)}  # mixed scales
        if mode == 1:
            return {"pct_export": r.uniform(102.0, 250.0), "pct_return": 95.0}  # >100%
        return {"ren_total": 90_000.0, "energy_total": 73_000.0}  # renewable > total

    def scale_tn(r, i):
        if i % 2 == 0:
            return {"pct_export": r.uniform(0.0, 0.99), "pct_return": r.uniform(0.0, 1.0)}
        return {"pct_export": r.uniform(2.0, 95.0), "pct_return": r.uniform(50.0, 100.0)}

    eval_single("T1-SCALE-UNIT", scale_unit.run, scale_tp, scale_tn)

    # 6. T1-VINTAGE-DRIFT (paired FY_t vs FY_{t-1})
    tp = fp = 0
    for i in range(n_per_class):
        prior = parse_xbrl_bytes(build_brsr_xml(energy_total=73_000.0, scope1=1_500.0), doc_key=f"PRIOR:{i}")
        mult = rng.choice([0.1, 0.75, 1.35, 10.0])
        metric = ["py_energy_total", "py_water_cons", "py_waste_total", "py_scope1", "py_scope2", "py_turnover"][i % 6]
        base_map = {
            "py_energy_total": 73_000.0, "py_water_cons": 80_000.0, "py_waste_total": 1_000.0,
            "py_scope1": 1_500.0, "py_scope2": 6_000.0, "py_turnover": 1e10,
        }
        cur_pos = parse_xbrl_bytes(build_brsr_xml(**{metric: base_map[metric] * mult}), doc_key=f"CUR_TP:{i}")
        if vintage_drift.run_pair(cur_pos, prior):
            tp += 1

        # Clean pair within 2.5% rounding drift
        drift = 1.0 + rng.uniform(-0.025, 0.025)
        cur_neg = parse_xbrl_bytes(
            build_brsr_xml(
                py_energy_total=73_000.0 * drift,
                py_water_cons=80_000.0 * drift,
                py_waste_total=1_000.0 * drift,
                py_scope1=1_500.0 * drift,
                py_scope2=6_000.0 * drift,
                py_turnover=1e10 * drift,
            ),
            doc_key=f"CUR_TN:{i}",
        )
        if vintage_drift.run_pair(cur_neg, prior):
            fp += 1

    results["T1-VINTAGE-DRIFT"] = {
        "tp": tp,
        "tp_total": n_per_class,
        "fp": fp,
        "tn_total": n_per_class,
        "tpr": tp / n_per_class,
        "fpr": fp / n_per_class,
    }

    # 7. T1-DENOM-SCALE (uniform multi-table turnover-denominator / scale mismatch)
    def denom_tp(r, i):
        mult = [1e7, 1e5, 1e-7, 1.35][i % 4]
        turnover = 10_000_000_000.0
        return {
            "turnover": turnover,
            "energy_int": (73_000.0 / turnover) * mult,
            "water_int": (80_000.0 / turnover) * mult,
            "waste_int": (1_000.0 / turnover) * mult,
            "s12_int": (7_500.0 / turnover) * mult,
        }

    def denom_tn(r, i):
        turnover = 10_000_000_000.0
        mode = i % 3
        if mode == 0:
            # Clean filing
            return {}
        if mode == 1:
            # Single-table error only (must NOT trigger uniform multi-table classifier)
            return {"energy_int": (73_000.0 / turnover) * 1e5}
        # Two divergent non-uniform ratios (energy 10x, water 0.1x) -> NOT uniform denominator
        return {
            "energy_int": (73_000.0 / turnover) * 10.0,
            "water_int": (80_000.0 / turnover) * 0.1,
        }

    eval_single("T1-DENOM-SCALE", denom_scale.run, denom_tp, denom_tn)
    return results


def main() -> int:
    res = run_benchmark(seed=42, n_per_class=30)
    print(f"{'DETECTOR':<18} {'TP':>7} {'FP':>7} {'TPR':>8} {'FPR':>8} {'STATUS':>8}")
    print("-" * 62)
    all_ok = True
    for det_id, m in res.items():
        ok = (m["tpr"] >= 0.95) and (m["fpr"] == 0.0)
        all_ok = all_ok and ok
        print(
            f"{det_id:<18} {m['tp']:>3}/{m['tp_total']:<3} {m['fp']:>3}/{m['tn_total']:<3} "
            f"{m['tpr']:>7.1%} {m['fpr']:>7.1%} {'PASS' if ok else 'FAIL':>8}"
        )
    if not all_ok:
        return 1
    print("\nALL 7 DETECTORS PASSED (210 TP + 210 TN benchmark).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
