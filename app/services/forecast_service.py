from __future__ import annotations

import logging as _logging

from app.core.config import REORDER_DAYS_THRESHOLD, REORDER_RESTOCK_DAYS, logger
from app.storage.database import query_daily_sales, query_inventory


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

    candidates = [
        row for row in items
        if row.get("status") in ("stockout", "low_stock")
        or (row.get("estimated_days_remaining") is not None and row["estimated_days_remaining"] <= REORDER_DAYS_THRESHOLD)
    ]
    if not candidates:
        return []

    # One query for every candidate's sales history (was one query per item).
    try:
        sales_by_item = query_daily_sales(store_id, [row["item_normalised"] for row in candidates], days_back=90)
    except Exception as exc:
        logger.error("forecast_service: sales query failed for %s: %s", store_id, exc)
        sales_by_item = {}

    suggestions = []
    for row in candidates:
        item_id = row["item_normalised"]
        estimated_qty = float(row.get("estimated_qty") or 0.0)
        expected_need, method = _compute_reorder_qty(sales_by_item.get(item_id, []), row.get("avg_daily_consumption"))
        # Order what the next REORDER_RESTOCK_DAYS need minus what is already on
        # the shelf; previously current stock was ignored and over-ordered.
        reorder_qty = (expected_need or 0) - estimated_qty
        if reorder_qty <= 0:
            continue
        suggestions.append(
            {
                "item_id": item_id,
                "qty_unit": row.get("qty_unit") or "",
                "current_qty": estimated_qty,
                "days_remaining": row.get("estimated_days_remaining"),
                "reorder_qty": round(reorder_qty, 1),
                "method": method,
            }
        )
    return suggestions


def _compute_reorder_qty(sales_data: list[dict], avg_consumption: float | None) -> tuple[float | None, str]:
    """Return (expected need over REORDER_RESTOCK_DAYS, method). Prophet first; falls back to averages."""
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
    """Run Prophet on sales_data; return total forecasted qty for REORDER_RESTOCK_DAYS ahead.

    Prophet is not in requirements.txt, so in the deployed Lambda this returns
    None and the average-consumption fallback is used.
    """
    try:
        import pandas as pd
        from prophet import Prophet  # type: ignore[import]
    except ImportError:
        return None

    try:
        _logging.getLogger("prophet").setLevel(_logging.WARNING)
        _logging.getLogger("cmdstanpy").setLevel(_logging.WARNING)

        df = pd.DataFrame(sales_data)
        df["ds"] = pd.to_datetime(df["ds"])
        df["y"] = pd.to_numeric(df["y"], errors="coerce").fillna(0.0).clip(lower=0)

        model = Prophet(yearly_seasonality=False, weekly_seasonality=True, daily_seasonality=False, uncertainty_samples=0)
        model.fit(df)
        forecast = model.predict(model.make_future_dataframe(periods=REORDER_RESTOCK_DAYS))
        total = float(forecast[forecast["ds"] > df["ds"].max()]["yhat"].clip(lower=0).sum())
        return total if total > 0 else None
    except Exception as exc:
        logger.error("Prophet forecast failed: %s", exc)
        return None
