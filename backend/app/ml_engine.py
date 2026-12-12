from pathlib import Path
from datetime import datetime, timezone
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier, GradientBoostingRegressor
from sklearn.multioutput import MultiOutputRegressor
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

MODEL_PATH = Path(__file__).resolve().parent / "model_bundle.joblib"

FEATURE_NAMES = [
    "water_speed_mps",
    "velocity_ratio",
    "water_level_pct",
    "flow_rate_ratio",
    "speed_delta_mps",
    "level_delta_cm",
    "rainfall_mm_hr",
]

FORECAST_FEATURE_NAMES = [
    *FEATURE_NAMES,
    "rain_forecast_3h_mm_hr",
    "upstream_pressure",
    "slope_factor",
]


def _generate_realistic_hydraulic_dataset(n_samples: int = 1800, extra_samples: list[dict] | None = None):
    """
    Generate realistic noisy Bengaluru stormwater & multi-horizon (+15m/+30m/+60m)
    telemetry regimes (sensor noise, heavy monsoon without blockage, early velocity-drop blockage, severe spillover).
    """
    rng = np.random.default_rng(42)
    rows = []
    f_rows = []
    y_block = []
    y_risk = []
    y_horizons = []  # [risk_15m, risk_30m, risk_60m]

    for i in range(n_samples):
        regime = i % 5  # 0: clear, 1: monsoon clear, 2: boundary turbulence, 3: early blockage, 4: severe flood
        rain = float(rng.uniform(0, 14) if regime in (0, 3) else rng.uniform(18, 82))
        rain_3h = float(np.clip(rain + rng.uniform(-6, 26), 0.0, 110.0))
        up_pressure = float(rng.uniform(0.0, 0.25) if regime in (0, 1) else rng.uniform(0.15, 1.0))
        slope = float(rng.uniform(0.6, 1.4))

        if regime == 0:
            level_pct = float(rng.uniform(10, 44))
            expected_v = 1.15 + 0.012 * level_pct
            speed = float(np.clip(expected_v + rng.normal(0, 0.22), 0.65, 2.7))
            flow_ratio = float(np.clip(0.25 + 0.008 * level_pct + rng.normal(0, 0.09), 0.12, 0.85))
            speed_delta = float(rng.normal(0.0, 0.14))
            level_delta = float(rng.normal(0.0, 1.1))
            blocked = 0
            risk = float(np.clip(10 + 0.35 * level_pct + 0.22 * rain + rng.normal(0, 4.0), 6, 38))
            r15 = float(np.clip(risk + 0.08 * rain_3h + rng.normal(0, 3.0), 8, 44))
            r30 = float(np.clip(risk + 0.14 * rain_3h + 3.0 * up_pressure + rng.normal(0, 3.5), 10, 52))
            r60 = float(np.clip(risk + 0.20 * rain_3h + 6.0 * up_pressure + rng.normal(0, 4.0), 10, 62))
        elif regime == 1:
            level_pct = float(rng.uniform(40, 74))
            expected_v = 1.25 + 0.015 * level_pct
            speed = float(np.clip(expected_v + rng.normal(0, 0.25), 0.88, 3.1))
            flow_ratio = float(np.clip(0.50 + 0.006 * level_pct + rng.normal(0, 0.10), 0.35, 1.15))
            speed_delta = float(rng.normal(0.04, 0.18))
            level_delta = float(rng.uniform(-0.4, 3.2))
            blocked = 0
            risk = float(np.clip(22 + 0.44 * level_pct + 0.25 * rain + rng.normal(0, 5.0), 26, 68))
            r15 = float(np.clip(risk + 0.12 * (rain_3h - rain) + 4.0 * up_pressure + rng.normal(0, 3.5), 25, 76))
            r30 = float(np.clip(risk + 0.18 * (rain_3h - rain) + 8.0 * up_pressure + rng.normal(0, 4.0), 26, 84))
            r60 = float(np.clip(risk + 0.25 * rain_3h * 0.4 + 10.0 * up_pressure + rng.normal(0, 4.5), 28, 90))
        elif regime == 2:
            level_pct = float(rng.uniform(35, 62))
            expected_v = 1.2 + 0.012 * level_pct
            speed = float(rng.uniform(0.58, 1.05))
            flow_ratio = float(rng.uniform(0.25, 0.55))
            speed_delta = float(rng.uniform(-0.45, 0.12))
            level_delta = float(rng.uniform(-0.5, 3.4))
            blocked = int(speed < 0.78 and level_delta > 0.8)
            risk = float(np.clip(36 + (1.0 - speed) * 24 + 0.25 * level_pct + rng.normal(0, 5.5), 32, 66))
            drift = 9.0 if blocked else 3.0
            r15 = float(np.clip(risk + drift + 0.10 * rain_3h + 6.0 * up_pressure + rng.normal(0, 4.0), 34, 82))
            r30 = float(np.clip(risk + drift * 1.7 + 0.16 * rain_3h + 10.0 * up_pressure + rng.normal(0, 4.5), 36, 90))
            r60 = float(np.clip(risk + drift * 2.3 + 0.22 * rain_3h + 14.0 * up_pressure + rng.normal(0, 5.0), 38, 96))
        elif regime == 3:
            # Early blockage: velocity drops BEFORE water hits 90% overflow -> steep +15m/+30m/+60m climb!
            level_pct = float(rng.uniform(38, 72))
            expected_v = 1.2 + 0.012 * level_pct
            speed = float(np.clip(rng.uniform(0.28, 0.78) + rng.normal(0, 0.08), 0.18, 0.92))
            flow_ratio = float(np.clip(rng.uniform(0.12, 0.42) + rng.normal(0, 0.06), 0.08, 0.52))
            speed_delta = float(rng.uniform(-0.85, -0.10))
            level_delta = float(rng.uniform(0.8, 5.5))
            blocked = 1
            risk = float(np.clip(48 + (1.0 - speed) * 28 + 0.28 * level_pct + rng.normal(0, 4.5), 44, 78))
            r15 = float(np.clip(risk + 12.0 + 0.12 * rain_3h + 6.0 * up_pressure + rng.normal(0, 3.5), 55, 95))
            r30 = float(np.clip(risk + 22.0 + 0.18 * rain_3h + 10.0 * up_pressure + rng.normal(0, 3.5), 68, 100))
            r60 = float(np.clip(risk + 30.0 + 0.22 * rain_3h + 12.0 * up_pressure + rng.normal(0, 3.5), 76, 100))
        else:
            level_pct = float(rng.uniform(66, 98))
            expected_v = 1.3 + 0.014 * level_pct
            speed = float(np.clip(rng.uniform(0.08, 0.44) + rng.normal(0, 0.06), 0.06, 0.55))
            flow_ratio = float(rng.uniform(0.05, 0.28))
            speed_delta = float(rng.uniform(-1.2, -0.12))
            level_delta = float(rng.uniform(2.0, 9.0))
            blocked = 1
            risk = float(np.clip(70 + 0.34 * level_pct + (0.6 - speed) * 22 + 0.14 * rain + rng.normal(0, 4.0), 74, 100))
            r15 = float(np.clip(risk + 8.0 + rng.normal(0, 2.5), 82, 100))
            r30 = float(np.clip(risk + 12.0 + rng.normal(0, 2.0), 88, 100))
            r60 = float(np.clip(risk + 16.0 + rng.normal(0, 2.0), 92, 100))

        vel_ratio = float(speed / max(expected_v, 0.2))
        base_feat = [speed, vel_ratio, level_pct, flow_ratio, speed_delta, level_delta, rain]
        rows.append(base_feat)
        f_rows.append([*base_feat, rain_3h, up_pressure, slope])
        y_block.append(blocked)
        y_risk.append(risk)
        y_horizons.append([r15, r30, r60])

    if extra_samples:
        for s in extra_samples:
            base_feat = [s[f] for f in FEATURE_NAMES]
            rows.append(base_feat)
            f_rows.append([*base_feat, s.get("rainfall_mm_hr", 4.0), 0.0, 1.0])
            y_block.append(int(s["blocked"]))
            y_risk.append(float(s["risk"]))
            rk = float(s["risk"])
            y_horizons.append([rk, rk, rk])

    return (
        np.array(rows, dtype=np.float32),
        np.array(f_rows, dtype=np.float32),
        np.array(y_block, dtype=np.int32),
        np.array(y_risk, dtype=np.float32),
        np.array(y_horizons, dtype=np.float32),
    )


class SmartDrainML:
    def __init__(self):
        self.clf = None
        self.reg = None
        self.forecast_reg = None
        self.metrics = {}
        self.verified_feedback: list[dict] = []
        self._load_or_train()

    def _load_or_train(self):
        if MODEL_PATH.exists():
            try:
                bundle = joblib.load(MODEL_PATH)
                if bundle.get("version") == 3 and bundle.get("forecast_reg") is not None:
                    self.clf = bundle["clf"]
                    self.reg = bundle["reg"]
                    self.forecast_reg = bundle["forecast_reg"]
                    self.metrics = bundle["metrics"]
                    self.verified_feedback = bundle.get("verified_feedback", [])
                    return
            except Exception:
                pass
        self.train()

    def train(self, extra_feedback: list[dict] | None = None):
        if extra_feedback:
            self.verified_feedback.extend(extra_feedback)

        X, X_f, y_block, y_risk, y_horizons = _generate_realistic_hydraulic_dataset(1800, self.verified_feedback)

        clf = Pipeline([
            ("scaler", StandardScaler()),
            ("rf", RandomForestClassifier(n_estimators=100, max_depth=8, random_state=42, n_jobs=1)),
        ])
        reg = Pipeline([
            ("scaler", StandardScaler()),
            ("gbr", GradientBoostingRegressor(n_estimators=110, max_depth=4, learning_rate=0.07, random_state=42)),
        ])
        forecast_reg = Pipeline([
            ("scaler", StandardScaler()),
            (
                "multi_gbr",
                MultiOutputRegressor(
                    GradientBoostingRegressor(n_estimators=100, max_depth=4, learning_rate=0.07, random_state=42)
                ),
            ),
        ])

        cv_acc = float(np.mean(cross_val_score(clf, X, y_block, cv=5, scoring="accuracy")))
        cv_f1 = float(np.mean(cross_val_score(clf, X, y_block, cv=5, scoring="f1")))
        cv_r2 = float(np.mean(cross_val_score(reg, X, y_risk, cv=5, scoring="r2")))
        cv_mae = float(-np.mean(cross_val_score(reg, X, y_risk, cv=5, scoring="neg_mean_absolute_error")))
        cv_f_mae = float(-np.mean(cross_val_score(forecast_reg, X_f, y_horizons, cv=5, scoring="neg_mean_absolute_error")))

        clf.fit(X, y_block)
        reg.fit(X, y_risk)
        forecast_reg.fit(X_f, y_horizons)

        rf_step = clf.named_steps["rf"]
        importances = {
            name: round(float(imp) * 100.0, 1)
            for name, imp in zip(FEATURE_NAMES, rf_step.feature_importances_)
        }

        self.clf = clf
        self.reg = reg
        self.forecast_reg = forecast_reg
        self.metrics = {
            "model_name": "StandardScaler + RF + Multi-Horizon GBR Forecaster (+15/+30/+60m)",
            "training_samples": int(len(X)),
            "verified_cleanup_samples": len(self.verified_feedback),
            "cv_blockage_accuracy_pct": round(cv_acc * 100.0, 2),
            "cv_blockage_f1_score": round(cv_f1, 4),
            "cv_risk_r2_score": round(cv_r2, 4),
            "cv_risk_mae_pct": round(cv_mae, 2),
            "cv_forecast_mae_pct": round(cv_f_mae, 2),
            "feature_importances_pct": importances,
            "last_trained_at": datetime.now(timezone.utc).isoformat(),
        }
        joblib.dump(
            {
                "version": 3,
                "clf": self.clf,
                "reg": self.reg,
                "forecast_reg": self.forecast_reg,
                "metrics": self.metrics,
                "verified_feedback": self.verified_feedback,
            },
            MODEL_PATH,
        )
        return self.metrics

    def record_verified_cleanup(self, water_speed_mps: float, level_pct: float, rainfall_mm_hr: float):
        self.verified_feedback.append(
            {
                "water_speed_mps": float(water_speed_mps),
                "velocity_ratio": float(water_speed_mps / 1.35),
                "water_level_pct": float(level_pct),
                "flow_rate_ratio": 0.45,
                "speed_delta_mps": 0.6,
                "level_delta_cm": -3.0,
                "rainfall_mm_hr": float(rainfall_mm_hr),
                "blocked": 0,
                "risk": 15.0,
            }
        )
        return self.train()

    def predict(
        self,
        water_speed_mps: float,
        water_level_cm: float,
        depth_cm: float,
        flow_rate_lps: float,
        capacity_lps: float,
        speed_delta_mps: float,
        level_delta_cm: float,
        rainfall_mm_hr: float,
        rain_forecast_3h_mm_hr: float = 0.0,
        upstream_pressure: float = 0.0,
        slope_factor: float = 1.0,
    ) -> dict:
        level_pct = float(np.clip(water_level_cm / max(depth_cm, 1.0) * 100.0, 0.0, 100.0))
        expected_v = 1.18 + 0.012 * level_pct
        velocity_ratio = float(water_speed_mps / max(expected_v, 0.2))
        flow_ratio = float(flow_rate_lps / max(capacity_lps, 1.0))

        base_vals = [
            float(water_speed_mps),
            velocity_ratio,
            level_pct,
            flow_ratio,
            float(speed_delta_mps),
            float(level_delta_cm),
            float(rainfall_mm_hr),
        ]
        features = np.array([base_vals], dtype=np.float32)
        f_features = np.array(
            [[*base_vals, float(rain_forecast_3h_mm_hr), float(upstream_pressure), float(slope_factor)]],
            dtype=np.float32,
        )

        block_prob = float(self.clf.predict_proba(features)[0][1]) * 100.0
        raw_risk = float(np.clip(self.reg.predict(features)[0], 5.0, 100.0))
        h_preds = self.forecast_reg.predict(f_features)[0]
        r15 = round(float(np.clip(h_preds[0], 5.0, 100.0)), 1)
        r30 = round(float(np.clip(h_preds[1], 5.0, 100.0)), 1)
        r60 = round(float(np.clip(h_preds[2], 5.0, 100.0)), 1)
        risk_tier_10 = int(min(100, max(10, round(raw_risk / 10.0) * 10)))

        # Explainable AI (XAI) local additive risk drivers (percentage-point impact relative to baseline 15%)
        vel_deficit = max(0.0, (expected_v - water_speed_mps) / max(expected_v, 0.2) * 100.0)
        v_driver = round(min(50.0, vel_deficit * 0.56 + max(0.0, -speed_delta_mps) * 12.0), 1)
        d_driver = round(max(-6.0, (level_pct - 22.0) * 0.55 + max(0.0, level_delta_cm) * 2.2), 1)
        r_driver = round(min(30.0, rainfall_mm_hr * 0.26 + max(0.0, rain_forecast_3h_mm_hr - rainfall_mm_hr) * 0.18), 1)
        c_driver = round(min(22.0, upstream_pressure * 18.0 + (1.0 - flow_ratio) * 6.0), 1)

        drivers = [
            {
                "factor": "Water Velocity Drop",
                "impact_pct": v_driver,
                "detail": f"{water_speed_mps:.2f} vs {expected_v:.2f} m/s expected ({vel_deficit:.0f}% deficit)",
            },
            {
                "factor": "Chamber Depth Load",
                "impact_pct": d_driver,
                "detail": f"{level_pct:.0f}% chamber full ({level_delta_cm:+.1f} cm/tick)",
            },
            {
                "factor": "Rain & 3h Forecast",
                "impact_pct": r_driver,
                "detail": f"{rainfall_mm_hr:.0f} mm/h now · {rain_forecast_3h_mm_hr:.0f} mm/h storm outlook",
            },
            {
                "factor": "Flow & Valley Cascade",
                "impact_pct": c_driver,
                "detail": f"Conveyance ratio {flow_ratio:.2f} · upstream load {upstream_pressure:.2f}",
            },
        ]
        drivers.sort(key=lambda x: abs(x["impact_pct"]), reverse=True)

        return {
            "ml_blockage_prob": round(block_prob, 1),
            "ml_flood_risk_pct": round(raw_risk, 1),
            "risk_tier_10": risk_tier_10,
            "expected_speed_mps": round(expected_v, 2),
            "velocity_deficit_pct": round(vel_deficit, 1),
            "forecast_horizons": {
                "t15": {
                    "minutes": 15,
                    "risk_pct": r15,
                    "predicted_depth_pct": round(float(np.clip(level_pct + (r15 - raw_risk) * 0.55, 8, 100)), 1),
                    "predicted_speed_mps": round(float(np.clip(water_speed_mps - max(0.0, (r15 - raw_risk) * 0.015), 0.1, 3.0)), 2),
                },
                "t30": {
                    "minutes": 30,
                    "risk_pct": r30,
                    "predicted_depth_pct": round(float(np.clip(level_pct + (r30 - raw_risk) * 0.65, 8, 100)), 1),
                    "predicted_speed_mps": round(float(np.clip(water_speed_mps - max(0.0, (r30 - raw_risk) * 0.020), 0.1, 3.0)), 2),
                },
                "t60": {
                    "minutes": 60,
                    "risk_pct": r60,
                    "predicted_depth_pct": round(float(np.clip(level_pct + (r60 - raw_risk) * 0.72, 8, 100)), 1),
                    "predicted_speed_mps": round(float(np.clip(water_speed_mps - max(0.0, (r60 - raw_risk) * 0.024), 0.1, 3.0)), 2),
                },
            },
            "xai_drivers": drivers,
        }


ml_model = SmartDrainML()
