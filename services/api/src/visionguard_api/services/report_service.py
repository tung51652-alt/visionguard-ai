from sqlalchemy.orm import Session
from sqlalchemy import func

from visionguard_api.models.violation import Violation
from visionguard_api.models.camera import Camera
from visionguard_api.models.user import User
from visionguard_api.schemas.report import (
    ReportSummaryOut,
    ViolationTypeSummary,
    CameraViolationSummary
)


class ReportService:
    @staticmethod
    def get_summary(db: Session) -> ReportSummaryOut:
        total_violations = db.query(Violation).filter(Violation.deleted_at.is_(None)).count()
        total_cameras = db.query(Camera).filter(Camera.deleted_at.is_(None)).count()
        total_users = db.query(User).filter(User.is_active == True).count()

        # Group by violation_type
        type_counts = (
            db.query(Violation.violation_type, func.count(Violation.id))
            .filter(Violation.deleted_at.is_(None))
            .group_by(Violation.violation_type)
            .all()
        )
        violations_by_type = [
            ViolationTypeSummary(violation_type=v_type, count=cnt)
            for v_type, cnt in type_counts
        ]

        # Group by camera
        cam_counts = (
            db.query(Camera.id, Camera.name, func.count(Violation.id))
            .join(Violation, Violation.camera_id == Camera.id)
            .filter(Camera.deleted_at.is_(None), Violation.deleted_at.is_(None))
            .group_by(Camera.id, Camera.name)
            .all()
        )
        violations_by_camera = [
            CameraViolationSummary(camera_id=c_id, camera_name=c_name, count=cnt)
            for c_id, c_name, cnt in cam_counts
        ]

        return ReportSummaryOut(
            total_violations=total_violations,
            total_cameras=total_cameras,
            total_users=total_users,
            violations_by_type=violations_by_type,
            violations_by_camera=violations_by_camera
        )


report_service = ReportService()
