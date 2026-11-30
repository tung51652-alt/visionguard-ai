from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from visionguard_api.core.deps import get_current_user, get_db
from visionguard_api.models.user import User
from visionguard_api.schemas.report import ReportSummaryOut
from visionguard_api.services.report_service import report_service

router = APIRouter()


@router.get("/summary", response_model=ReportSummaryOut)
def get_report_summary(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """API tổng hợp báo cáo và thống kê vi phạm an toàn lao động."""
    return report_service.get_summary(db)
