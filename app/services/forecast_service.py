from __future__ import annotations

import logging as _logging

from app.core.config import REORDER_DAYS_THRESHOLD, REORDER_RESTOCK_DAYS, logger
from app.storage.database import query_inventory, query_item_daily_sales


def get_reorder_suggestions(store_id: str) -> list[dict]:
    """Return items that need reordering with suggested quantities.

    Each entry: {item_id, qty_unit, current_qty, days_remaining, reorder_qty, method}
    method: "prophet" | "avg_consumption"
    """
    try:
        items = query_inventory(store_id)
    except Exception as exc:
        logger.error("forecast_service: query_inventory failed for %s: %s", store_id, exc)
        return []

    suggestions = []
    for row in items:
        item_id = row["item_normalised"]
        status = row.get("status", "unknown")
        estimated_qty = float(row.get("estimated_qty") or 0.0)
        qty_unit = row.get("qty_unit") or ""
        days_remaining = row.get("estimated_days_remaining")
        avg_consumption = row.get("avg_daily_consumption")

        needs_reorder = status in ("stockout", "low_stock") or (
            days_remaining is not None and days_remaining <= REORDER_DAYS_THRESHOLD
        )
        if not needs_reorder:
            continue

        expected_need, method = _compute_reorder_qty(store_id, item_id, avg_consumption)
        # Order what the next REORDER_RESTOCK_DAYS need minus what is already on
        # the shelf; previously current stock was ignored and over-ordered.
        reorder_qty = (expected_need or 0) - estimated_qty
        if reorder_qty <= 0:
            continue

        suggestions.append(
            {
                "item_id": item_id,
                "qty_unit": qty_unit,
                "current_qty": estimated_qty,
                "days_remaining": days_remaining,
                "reorder_qty": round(reorder_qty, 1),
                "method": method,
            }
        )

    return suggestions


def _compute_reorder_qty(
    store_id: str, item_id: str, avg_consumption: float | None
) -> tuple[float | None, str]:
    """Return (reorder_qty, method). Prophet first; falls back to avg_consumption."""
    try:
        sales_data = query_item_daily_sales(store_id, item_id, days_back=90)
    except Exception as exc:
        logger.error("forecast_service: sales query failed for %s/%s: %s", store_id, item_id, exc)
        sales_data = []

    if len(sales_data) >= 14:
        prophet_qty = _prophet_forecast(sales_data)
        if prophet_qty is not None:
            return prophet_qty, "prophet"

    if avg_consumption and avg_consumption > 0:
        return avg_consumption * REORDER_RESTOCK_DAYS, "avg_consumption"

    if sales_data:
        avg = sum(p["y"] for p in sales_data) / len(sales_data)
        if avg > 0:
            return avg * REORDER_RESTOCK_DAYS, "avg_consumption"

    return None, "none"


def _prophet_forecast(sales_data: list[dict]) -> float | None:
    """Run Prophet on sales_data; return total forecasted qty for REORDER_RESTOCK_DAYS ahead."""
    try:
        import pandas as pd
        from prophet import Prophet  # type: ignore[import]
    except ImportError:
        logger.warning("Prophet/pandas not installed — using avg_consumption fallback")
        return None

    try:
        _logging.getLogger("prophet").setLevel(_logging.WARNING)
        _logging.getLogger("cmdstanpy").setLevel(_logging.WARNING)

        df = pd.DataFrame(sales_data)
        df["ds"] = pd.to_datetime(df["ds"])
        df["y"] = pd.to_numeric(df["y"], errors="coerce").fillna(0.0).clip(lower=0)

        model = Prophet(
            yearly_seasonality=False,
            weekly_seasonality=True,
            daily_seasonality=False,
            uncertainty_samples=0,
        )
        model.fit(df)

        future = model.make_future_dataframe(periods=REORDER_RESTOCK_DAYS)
        forecast = model.predict(future)

        last_ds = df["ds"].max()
        future_rows = forecast[forecast["ds"] > last_ds]
        total = float(future_rows["yhat"].clip(lower=0).sum())

        logger.info(
            "Prophet forecast %.1f units over %d days for item (store=%s)",
            total,
            REORDER_RESTOCK_DAYS,
            "masked",
        )
        return total if total > 0 else None
    except Exception as exc:
        logger.error("Prophet forecast failed: %s", exc)
        return None
