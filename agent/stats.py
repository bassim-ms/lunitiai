"""Technical metrics (ported from the MVP's overview). Shown under "Technical details", not on Home."""
from datetime import datetime, timedelta, timezone

from . import db

COST_NOTE = "Unavailable: the AI provider routes across free tiers and does not report pricing."


def technical_stats() -> dict:
    with db.connect() as conn:
        t = db.row(conn.execute(
            "SELECT COUNT(*) total, SUM(status='success') success, SUM(status='failed') failed, SUM(status='running') running,"
            " AVG(CASE WHEN status='success' THEN latency_ms END) avg_latency, SUM(input_tokens) in_tok,"
            " SUM(output_tokens) out_tok, SUM(total_tokens) tot_tok, SUM(total_tokens IS NOT NULL) with_usage FROM ai_calls").fetchone())
        now = datetime.now(timezone.utc)
        since_d = (now - timedelta(days=13)).date()
        raw = {r["b"]: r for r in conn.execute(
            "SELECT substr(created_at,1,10) b, SUM(status='success') s, SUM(status='failed') f FROM ai_calls"
            " WHERE created_at >= ? GROUP BY b", (since_d.isoformat(),))}
        daily = []
        for i in range(14):
            d = (since_d + timedelta(days=i)).isoformat()
            r = raw.get(d)
            daily.append({"day": d, "success": r["s"] if r else 0, "failed": r["f"] if r else 0})
        models = db.rows(conn.execute(
            "SELECT COALESCE(model_used, model_requested) model, COUNT(*) count,"
            " AVG(CASE WHEN status='success' THEN latency_ms END) avg_latency FROM ai_calls GROUP BY model ORDER BY count DESC LIMIT 8"))
        errors = db.rows(conn.execute(
            "SELECT id, created_at, error, error_type FROM ai_calls WHERE status='failed' ORDER BY created_at DESC LIMIT 5"))
    total = t["total"] or 0
    return {
        "ai_calls": total, "success": t["success"] or 0, "failed": t["failed"] or 0, "running": t["running"] or 0,
        "success_rate": round(100 * (t["success"] or 0) / total, 1) if total else None,
        "avg_latency_ms": round(t["avg_latency"]) if t["avg_latency"] else None,
        "input_tokens": t["in_tok"], "output_tokens": t["out_tok"], "total_tokens": t["tot_tok"],
        "calls_with_usage": t["with_usage"] or 0,
        "estimated_cost": None, "cost_note": COST_NOTE,
        "daily": daily, "models": models, "recent_errors": errors,
    }
