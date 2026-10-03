from fastapi import APIRouter
from app.schemas.health_monitor import (
    HealthAlertItem,
    HealthMonitorConfig,
    HealthMonitorStatus,
)
from app.services.health_monitor_service import health_monitor_service

router = APIRouter(prefix="/health_monitor", tags=["Health & Screen Monitor"])


@router.get("/status", response_model=HealthMonitorStatus)
def get_health_monitor_status():
    """
    Returns real-time health and screen time metrics, including current session duration,
    idle status, active window, and unread proactive wellness alerts.
    """
    return health_monitor_service.get_status()


@router.post("/config", response_model=HealthMonitorConfig)
def update_health_monitor_config(config: HealthMonitorConfig):
    """
    Updates configuration for intervals, thresholds, and persona tone.
    """
    return health_monitor_service.update_config(config)


@router.get("/alerts", response_model=list[HealthAlertItem])
def get_active_alerts():
    """
    Returns all active (non-dismissed) health and wellness notifications.
    """
    return [a for a in health_monitor_service.alerts if not a.dismissed]


@router.post("/dismiss/{alert_id}")
def dismiss_alert(alert_id: str):
    """
    Dismisses a proactive wellness alert by ID.
    """
    success = health_monitor_service.dismiss_alert(alert_id)
    return {"success": success, "alert_id": alert_id}
