import base64
import io
import unittest
from types import SimpleNamespace
from PIL import Image
from app.engine import assess, assess_ml
from app.seed import SEED_DRAINS, hash_pin
from app.bbmp_directory import find_nearest_bbmp, calculate_response_metrics
from app.cv_analyzer import analyze_drain_photo, hamming_distance_hex, UPLOAD_DIR
from app.ml_engine import ml_model
from app.rajakaluve_paths import get_rajakaluve_waypoints
from app.dispatcher import build_handoff_links
from app.ai_agent import ask_agent_with_tools


def _make_b64_png(rgb_tuple) -> str:
    img = Image.new("RGB", (64, 64), rgb_tuple)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


class TestHydraulicMLEngine(unittest.TestCase):
    def test_ml_model_realistic_cv_metrics(self):
        acc = ml_model.metrics.get("cv_blockage_accuracy_pct", 0)
        self.assertGreaterEqual(acc, 85.0)
        self.assertLess(acc, 100.0)  # Realistic noisy hydraulic data, not 100% synthetic
        self.assertGreaterEqual(ml_model.metrics.get("training_samples", 0), 1800)

    def test_normal_reading_has_low_risk_tier(self):
        drain = SimpleNamespace(depth_cm=120, width_cm=80, capacity_lps=40)
        current = SimpleNamespace(
            water_level_cm=22, flow_rate_lps=18, water_speed_mps=1.45, rainfall_mm_hr=2
        )
        previous = SimpleNamespace(
            water_level_cm=21, flow_rate_lps=18, water_speed_mps=1.46
        )
        res = assess_ml(current, previous, drain)
        self.assertLessEqual(res["risk_tier_10"], 40)
        self.assertEqual(res["severity"], "NORMAL")

    def test_early_water_speed_drop_predicts_blockage_before_overflow(self):
        drain = SimpleNamespace(depth_cm=120, width_cm=80, capacity_lps=40)
        current = SimpleNamespace(
            water_level_cm=66, flow_rate_lps=6.0, water_speed_mps=0.30, rainfall_mm_hr=15
        )
        previous = SimpleNamespace(
            water_level_cm=58, flow_rate_lps=17.0, water_speed_mps=1.18
        )
        res = assess_ml(current, previous, drain)
        self.assertGreaterEqual(res["blockage_score"], 50)
        self.assertGreater(res["flood_risk_score"], 40)

    def test_cv_mobilenet_onnx_photo_verification(self):
        muddy_before = _make_b64_png((75, 58, 35))
        clear_after = _make_b64_png((45, 135, 195))
        res_before = analyze_drain_photo(muddy_before, mode="before", save_name="test_unit_before.png")
        res_after = analyze_drain_photo(clear_after, mode="after", save_name="test_unit_after.png")
        self.assertEqual(res_before["vision_model"], "MobileNetV2-ONNX")
        self.assertNotEqual(res_before["sha256"], res_after["sha256"])
        self.assertTrue((UPLOAD_DIR / "test_unit_before.png").exists())
        self.assertEqual(hamming_distance_hex(res_before["dhash"], res_before["dhash"]), 0)

    def test_rajakaluve_geometry_and_dispatch_links(self):
        geom = get_rajakaluve_waypoints("BSG-01", "BSG-02", [])
        self.assertGreaterEqual(len(geom["waypoints"]), 4)
        nearest = find_nearest_bbmp(12.9415, 77.5659, 80)
        links = build_handoff_links(nearest, {"code": "BSG-01", "zone": "Bull Temple Rd", "latitude": 12.9415, "longitude": 77.5659}, 80, "Test")
        self.assertIn("wa.me", links["whatsapp_url"])
        self.assertIn("maps.google.com", links["maps_url"])

    def test_officer_pin_hashing_and_seed(self):
        self.assertEqual(hash_pin("1533"), hash_pin("1533"))
        self.assertEqual(len(SEED_DRAINS), 20)

    def test_multistep_forecast_and_xai_drivers(self):
        drain = SimpleNamespace(depth_cm=140, width_cm=100, capacity_lps=60, elevation_m=890.0)
        current = SimpleNamespace(water_level_cm=86, flow_rate_lps=7.0, water_speed_mps=0.28, rainfall_mm_hr=38.0)
        previous = SimpleNamespace(water_level_cm=76, flow_rate_lps=22.0, water_speed_mps=1.15)
        res_cascade = assess_ml(current, previous, drain, rain_forecast_3h_mm_hr=48.0, upstream_pressure=0.6)
        self.assertIn("forecast_horizons", res_cascade)
        self.assertIn("t60", res_cascade["forecast_horizons"])
        self.assertGreater(res_cascade["forecast_horizons"]["t30"]["risk_pct"], 50.0)
        self.assertGreaterEqual(len(res_cascade["xai_drivers"]), 4)
        self.assertEqual(res_cascade["signature"], "CRITICAL_SPILL_CASCADE")
        res_early = assess_ml(
            SimpleNamespace(water_level_cm=64, flow_rate_lps=8.0, water_speed_mps=0.35, rainfall_mm_hr=12.0),
            previous,
            drain,
            rain_forecast_3h_mm_hr=15.0,
            upstream_pressure=0.0,
        )
        self.assertEqual(res_early["signature"], "EARLY_BLOCKAGE_DROP")

    def test_autonomous_tool_agent_forecast_and_solve(self):
        fake_snap = {
            "nodes": [
                {
                    "drain": {"code": "BLR-18", "zone": "Manyata & Nagawara", "name": "Nagawara Drain", "depth_cm": 165},
                    "reading": {"water_speed_mps": 0.25, "water_level_cm": 135},
                    "assessment": {
                        "risk_tier_10": 90,
                        "flood_risk_score": 90.0,
                        "signature": "EARLY_BLOCKAGE_DROP",
                        "xai_drivers": [{"factor": "Water Velocity Drop", "impact_pct": 46.5, "detail": "0.25 vs 1.98 m/s"}],
                        "forecast_horizons": {"t15": {"risk_pct": 92.0}, "t30": {"risk_pct": 95.0}, "t60": {"risk_pct": 98.0}},
                    },
                    "bbmp_nearest": {"office_name": "BBMP Yelahanka Zone", "phone": "080-2363 6671"},
                }
            ],
            "weather": {"temperature_c": 22.0, "current_rain_mm_hr": 12.0, "next_3h_max_rain_prob_pct": 80, "next_3h_max_rain_mm_hr": 38.0},
        }
        forecast_ans = ask_agent_with_tools("Show +60m flood forecast", fake_snap)
        self.assertIn("Multi-Horizon Forecast", forecast_ans["answer"])
        called = []
        solve_ans = ask_agent_with_tools("Solve Manyata autonomously", fake_snap, solve_callback=lambda c, s: called.append((c, s)) or {"office_name": "BBMP Yelahanka"})
        self.assertEqual(called, [("BLR-18", "USER_OR_AGENT_TOOL")])
        self.assertIn("Self-healing initiated", solve_ans["answer"])

    def test_flow_risk_index_and_potential_blockage_detection(self):
        # Non-blocked drain showing early velocity deficit, deceleration & upstream cascade pressure
        drain = SimpleNamespace(depth_cm=150, width_cm=85, capacity_lps=60, elevation_m=884.0)
        current = SimpleNamespace(water_level_cm=78, flow_rate_lps=22.0, water_speed_mps=0.72, rainfall_mm_hr=32.0)
        previous = SimpleNamespace(water_level_cm=70, flow_rate_lps=34.0, water_speed_mps=1.18)
        res = assess_ml(current, previous, drain, rain_forecast_3h_mm_hr=48.0, upstream_pressure=0.65)
        self.assertIn("flow_risk_index", res)
        self.assertGreater(res["flow_risk_index"], 35.0)
        self.assertIn(res["blockage_state"], ("BLOCKED_NOW", "HIGH_POTENTIAL", "MODERATE_POTENTIAL"))
        self.assertGreaterEqual(res["potential_blockage_score"], 28.0)
        self.assertTrue(len(res["potential_blockage_reasons"]) >= 1)

        # High-utilization surcharge peak without blockage
        surcharge_curr = SimpleNamespace(water_level_cm=95, flow_rate_lps=56.0, water_speed_mps=1.95, rainfall_mm_hr=40.0)
        surcharge_prev = SimpleNamespace(water_level_cm=92, flow_rate_lps=54.0, water_speed_mps=1.90)
        surcharge_res = assess_ml(surcharge_curr, surcharge_prev, drain, rain_forecast_3h_mm_hr=45.0, upstream_pressure=0.1)
        self.assertEqual(surcharge_res["flow_regime"], "SURCHARGE_PEAK")
        self.assertGreater(surcharge_res["flow_utilization_pct"], 85.0)

    def test_bbmp_response_time_and_copilot_new_tools(self):
        nearest = find_nearest_bbmp(12.9177, 77.6238, 80, rainfall_mm_hr=30.0)
        self.assertIn("estimated_arrival_min", nearest)
        self.assertIn("sla_target_min", nearest)
        self.assertGreater(nearest["estimated_arrival_min"], 2.0)

        resp = calculate_response_metrics(2.0, severity="CRITICAL", rainfall_mm_hr=40.0)
        self.assertEqual(resp["sla_target_min"], 15.0)

        fake_snap = {
            "nodes": [
                {
                    "drain": {"code": "BLR-08", "zone": "Silk Board / HSR", "name": "Silk Board Culvert", "region": "South-East", "depth_cm": 150, "capacity_lps": 70},
                    "reading": {"water_speed_mps": 0.42, "water_level_cm": 98, "flow_rate_lps": 18.0},
                    "assessment": {
                        "risk_tier_10": 80,
                        "flood_risk_score": 78.0,
                        "blockage_score": 72.0,
                        "potential_blockage_score": 78.0,
                        "blockage_state": "BLOCKED_NOW",
                        "potential_blockage_reasons": ["Active blockage detected (72% obstruction)"],
                        "flow_risk_index": 76.5,
                        "flow_risk_grade": "CRITICAL",
                        "flow_regime": "CHOKED_BACKFLOW",
                        "flow_utilization_pct": 25.7,
                        "flow_risk_rank": 1,
                        "signature": "EARLY_BLOCKAGE_DROP",
                        "xai_drivers": [{"factor": "Water Velocity Drop", "impact_pct": 38.0, "detail": "0.42 vs 1.85 m/s"}],
                        "forecast_horizons": {"t15": {"risk_pct": 80.0}, "t30": {"risk_pct": 84.0}, "t60": {"risk_pct": 88.0}},
                    },
                    "bbmp_nearest": nearest,
                },
                {
                    "drain": {"code": "BLR-09", "zone": "Bellandur & Ecospace", "name": "Bellandur Spillway", "region": "East / ORR", "depth_cm": 180, "capacity_lps": 95},
                    "reading": {"water_speed_mps": 0.92, "water_level_cm": 82, "flow_rate_lps": 52.0},
                    "assessment": {
                        "risk_tier_10": 40,
                        "flood_risk_score": 38.0,
                        "blockage_score": 28.0,
                        "potential_blockage_score": 56.0,
                        "blockage_state": "HIGH_POTENTIAL",
                        "potential_blockage_reasons": ["Upstream debris/spill cascade pressure (0.72)"],
                        "flow_risk_index": 54.2,
                        "flow_risk_grade": "MODERATE",
                        "flow_regime": "SLOWING_CONVEYANCE",
                        "flow_utilization_pct": 54.7,
                        "flow_risk_rank": 2,
                        "signature": "CLEAN_FLOW",
                        "xai_drivers": [{"factor": "Flow & Valley Cascade", "impact_pct": 18.0, "detail": "upstream 0.72"}],
                        "forecast_horizons": {"t15": {"risk_pct": 44.0}, "t30": {"risk_pct": 51.0}, "t60": {"risk_pct": 59.0}},
                    },
                    "bbmp_nearest": nearest,
                },
            ],
            "alerts": [
                {
                    "id": 1,
                    "drain_code": "BLR-08",
                    "zone": "Silk Board / HSR",
                    "severity": "CRITICAL",
                    "status": "BBMP_NOTIFIED",
                    "risk_pct": 80,
                    "bbmp_office_name": nearest["office_name"],
                    "bbmp_phone": nearest["phone"],
                    "bbmp_distance_km": nearest["distance_km"],
                    "dispatch_response_time_sec": 0.4,
                    "estimated_arrival_min": nearest["estimated_arrival_min"],
                    "sla_target_min": 15.0,
                    "sla_status": "WITHIN_SLA",
                }
            ],
            "weather": {"temperature_c": 22.0, "current_rain_mm_hr": 18.0, "next_3h_max_rain_prob_pct": 85, "next_3h_max_rain_mm_hr": 42.0},
        }

        pot_ans = ask_agent_with_tools("Give me the potential drains to be blocked", fake_snap)
        self.assertIn("Bellandur", pot_ans["answer"])
        self.assertEqual(pot_ans["data"]["type"], "blockage_outlook")

        rank_ans = ask_agent_with_tools("Give me flow risk index and risk ranking", fake_snap)
        self.assertEqual(rank_ans["data"]["type"], "risk_ranking")
        self.assertEqual(rank_ans["locate_drain_code"], "BLR-08")

        bbmp_ans = ask_agent_with_tools("Which BBMP received the alert and what is the response time?", fake_snap)
        self.assertEqual(bbmp_ans["data"]["type"], "bbmp_dispatch")
        self.assertIn("0.4s", bbmp_ans["answer"])

        called = []
        fuzzy_info = ask_agent_with_tools("Explain Silk Board", fake_snap, solve_callback=lambda c, s: called.append(c))
        self.assertEqual(called, [])
        self.assertEqual(fuzzy_info["locate_drain_code"], "BLR-08")

    def test_exif_gps_photo_extraction(self):
        from PIL import Image as PILImage
        img = PILImage.new("RGB", (64, 64), (80, 60, 40))
        exif = PILImage.Exif()
        # 12 deg 58 min 17.76 sec N, 77 deg 35 min 40.56 sec E (Bengaluru Vidhana Soudha)
        exif[0x8825] = {
            1: "N",
            2: (12.0, 58.0, 17.76),
            3: "E",
            4: (77.0, 35.0, 40.56),
        }
        buf = io.BytesIO()
        img.save(buf, format="JPEG", exif=exif.tobytes())
        b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        res = analyze_drain_photo(b64, mode="before", save_name="test_gps_before.png")
        self.assertIsNotNone(res["exif_gps"])
        self.assertAlmostEqual(res["exif_gps"]["latitude"], 12.9716, places=3)
        self.assertAlmostEqual(res["exif_gps"]["longitude"], 77.5946, places=3)

    def test_domino_cascade_traffic_reroute_and_thinking_assistant(self):
        from app.simulator import build_domino_cascades, build_traffic_reroutes

        nodes = [
            {
                "drain": {"id": 1, "code": "BLR-08", "zone": "Silk Board / HSR", "latitude": 12.9177, "longitude": 77.6238, "depth_cm": 150.0, "capacity_lps": 70.0, "downstream_code": "BLR-09"},
                "reading": {"water_level_cm": 126.0, "flow_rate_lps": 68.0, "water_speed_mps": 0.45, "rainfall_mm_hr": 45.0, "sensor_online": True},
                "assessment": {"flood_risk_score": 84.0, "blockage_score": 78.0, "flow_risk_index": 86.0},
            },
            {
                "drain": {"id": 2, "code": "BLR-09", "zone": "Bellandur & Ecospace", "latitude": 12.9279, "longitude": 77.6762, "depth_cm": 180.0, "capacity_lps": 95.0, "downstream_code": None},
                "reading": {"water_level_cm": 60.0, "flow_rate_lps": 40.0, "water_speed_mps": 1.15, "rainfall_mm_hr": 45.0, "sensor_online": True},
                "assessment": {"flood_risk_score": 32.0, "blockage_score": 12.0, "flow_risk_index": 35.0},
            },
        ]
        by_code = {n["drain"]["code"]: n for n in nodes}
        cascades = build_domino_cascades(nodes, by_code)
        self.assertEqual(len(cascades), 1)
        self.assertEqual(cascades[0]["root_code"], "BLR-08")
        self.assertEqual(cascades[0]["affected_chain"][0]["code"], "BLR-09")

        reroutes = build_traffic_reroutes(nodes, by_code, cascades)
        self.assertGreaterEqual(len(reroutes), 2)
        silk = next(r for r in reroutes if r["drain_code"] == "BLR-08")
        self.assertIn("HSR Sector 2", silk["detour_route"])

        snap = {"nodes": nodes, "domino_cascades": cascades, "traffic_reroutes": reroutes, "alerts": [], "weather": {}}
        dom_q = ask_agent_with_tools("Analyze domino cascade", snap)
        self.assertEqual(dom_q["data"]["type"], "domino_cascades")
        self.assertEqual(dom_q["action_button"]["kind"], "domino_fix")

        trf_q = ask_agent_with_tools("Traffic rerouting status", snap)
        self.assertEqual(trf_q["data"]["type"], "traffic_reroutes")
        self.assertEqual(trf_q["action_button"]["kind"], "traffic_fix")

        dom_fixed = []
        ask_agent_with_tools("fix domino at BLR-08", snap, domino_callback=lambda c: (dom_fixed.append(c) or {"chain_codes": ["BLR-08", "BLR-09"]}))
        self.assertEqual(dom_fixed, ["BLR-08"])

        trf_fixed = []
        ask_agent_with_tools("reroute traffic at BLR-08", snap, traffic_callback=lambda c, m: (trf_fixed.append((c, m)) or {"road_name": "Silk Board", "detour_route": "HSR"}))
        self.assertEqual(trf_fixed, [("BLR-08", "FIX_CORRIDOR")])


if __name__ == "__main__":
    unittest.main()
