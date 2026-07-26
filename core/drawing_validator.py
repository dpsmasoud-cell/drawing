"""
Drawing QA Engine.

Performs a comprehensive quality audit on the DrawingBuildResult and
produces a QAReport with:
    - Drawing Quality Score (0-100%)
    - List of QA checks (each pass/warn/fail)
    - List of warnings
    - List of errors
    - Recommendations

Checks (from spec):
    ✓ Assembly exists
    ✓ Template exists
    ✓ Correct Assembly Type
    ✓ All required views created
    ✓ No major overlaps
    ✓ No duplicate marks
    ✓ Parts classified
    ✓ Bolts marked
    ✓ Required dimensions exist
    ✓ Table exists
    ✓ Title block exists
    ✓ Paper size valid
    ✓ Scale valid
    ✓ Drawing density acceptable

The QAReport is consumed by the Drawing Builder and the GUI.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from core.logger import get_logger

if TYPE_CHECKING:
    # Avoid circular import — DrawingBuildResult is only used for type hints
    from core.drawing_builder import DrawingBuildResult

log = get_logger("core.qa")


class QACheckStatus(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@dataclass
class QACheck:
    name: str
    status: QACheckStatus
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status.value,
            "detail": self.detail,
        }


@dataclass
class QAReport:
    quality_score: float = 0.0  # 0-100
    tier: str = "good"  # "good" / "acceptable" / "poor"
    checks: List[QACheck] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    summary: str = ""

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.checks if c.status == QACheckStatus.PASS)

    @property
    def warn_count(self) -> int:
        return sum(1 for c in self.checks if c.status == QACheckStatus.WARN)

    @property
    def fail_count(self) -> int:
        return sum(1 for c in self.checks if c.status == QACheckStatus.FAIL)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "quality_score": self.quality_score,
            "tier": self.tier,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": self.warnings,
            "errors": self.errors,
            "recommendations": self.recommendations,
            "summary": self.summary,
            "passed_count": self.passed_count,
            "warn_count": self.warn_count,
            "fail_count": self.fail_count,
        }


class DrawingQA:
    """Quality audit engine for a DrawingBuildResult."""

    # Per-check weight in the quality score (out of 100 total)
    CHECK_WEIGHTS: Dict[str, float] = {
        "assembly_exists": 10.0,
        "template_exists": 5.0,
        "correct_assembly_type": 5.0,
        "required_views_created": 10.0,
        "no_major_overlaps": 8.0,
        "no_duplicate_marks": 8.0,
        "parts_classified": 10.0,
        "bolts_marked": 5.0,
        "required_dimensions_exist": 10.0,
        "table_exists": 5.0,
        "title_block_exists": 5.0,
        "paper_size_valid": 5.0,
        "scale_valid": 5.0,
        "density_acceptable": 5.0,
        "unknown_prefixes_managed": 4.0,
    }

    def audit(self, result: DrawingBuildResult) -> QAReport:
        report = QAReport()

        # ---- Run each check ----
        self._check_assembly_exists(result, report)
        self._check_template_exists(result, report)
        self._check_correct_assembly_type(result, report)
        self._check_required_views_created(result, report)
        self._check_no_major_overlaps(result, report)
        self._check_no_duplicate_marks(result, report)
        self._check_parts_classified(result, report)
        self._check_bolts_marked(result, report)
        self._check_required_dimensions_exist(result, report)
        self._check_table_exists(result, report)
        self._check_title_block_exists(result, report)
        self._check_paper_size_valid(result, report)
        self._check_scale_valid(result, report)
        self._check_density_acceptable(result, report)
        self._check_unknown_prefixes_managed(result, report)

        # ---- Compute quality score ----
        score = 0.0
        for check in report.checks:
            weight = self.CHECK_WEIGHTS.get(check.name, 0.0)
            if check.status == QACheckStatus.PASS:
                score += weight
            elif check.status == QACheckStatus.WARN:
                score += weight * 0.5  # half credit for warnings

        report.quality_score = min(100.0, score)

        # Tier
        if report.quality_score >= 85:
            report.tier = "good"
        elif report.quality_score >= 60:
            report.tier = "acceptable"
        else:
            report.tier = "poor"

        # Build summary
        report.summary = (
            f"{report.passed_count} passed, "
            f"{report.warn_count} warnings, "
            f"{report.fail_count} failures "
            f"(quality={report.quality_score:.1f}%, tier={report.tier})"
        )

        # Recommendations
        if report.fail_count > 0:
            report.recommendations.append(
                f"Fix {report.fail_count} failing check(s) before deploying this drawing"
            )
        if report.warn_count > 3:
            report.recommendations.append(
                "High warning count - review the drawing plan for potential issues"
            )

        log.info(f"Drawing QA: {report.summary}")
        return report

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------
    def _check_assembly_exists(self, result: DrawingBuildResult, report: QAReport) -> None:
        plan = result.plan
        if plan.assembly_position and plan.assembly_position != "":
            report.checks.append(QACheck(
                name="assembly_exists",
                status=QACheckStatus.PASS,
                detail=f"Assembly {plan.assembly_position} found",
            ))
        else:
            report.checks.append(QACheck(
                name="assembly_exists",
                status=QACheckStatus.FAIL,
                detail="No assembly position set",
            ))
            report.errors.append("Assembly does not exist")

    def _check_template_exists(self, result: DrawingBuildResult, report: QAReport) -> None:
        if result.template and result.template.exists:
            report.checks.append(QACheck(
                name="template_exists",
                status=QACheckStatus.PASS,
                detail=f"Template {result.template.name} loaded ({result.template.size_bytes} bytes)",
            ))
        else:
            report.checks.append(QACheck(
                name="template_exists",
                status=QACheckStatus.WARN,
                detail="Template file missing - drawing will use defaults",
            ))
            report.warnings.append("Template file not found - configure path in Settings")

    def _check_correct_assembly_type(self, result: DrawingBuildResult, report: QAReport) -> None:
        plan = result.plan
        if plan.assembly_type and plan.assembly_type != "UNKNOWN":
            report.checks.append(QACheck(
                name="correct_assembly_type",
                status=QACheckStatus.PASS,
                detail=f"Assembly type: {plan.assembly_type}",
            ))
        else:
            report.checks.append(QACheck(
                name="correct_assembly_type",
                status=QACheckStatus.WARN,
                detail="Assembly type is UNKNOWN - prefix may need to be added to rule engine",
            ))
            report.warnings.append("Unknown assembly type - prefix not recognized")

    def _check_required_views_created(self, result: DrawingBuildResult, report: QAReport) -> None:
        view_count = len(result.view_specs)
        if view_count >= 3:
            report.checks.append(QACheck(
                name="required_views_created",
                status=QACheckStatus.PASS,
                detail=f"{view_count} views created (FRONT/TOP/SIDE + extras)",
            ))
        elif view_count >= 1:
            report.checks.append(QACheck(
                name="required_views_created",
                status=QACheckStatus.WARN,
                detail=f"Only {view_count} view(s) created - consider adding FRONT/TOP/SIDE",
            ))
            report.warnings.append(f"Only {view_count} views - typical assembly needs 3+")
        else:
            report.checks.append(QACheck(
                name="required_views_created",
                status=QACheckStatus.FAIL,
                detail="No views created",
            ))
            report.errors.append("No views were created")

    def _check_no_major_overlaps(self, result: DrawingBuildResult, report: QAReport) -> None:
        if result.layout_optimization:
            overlap_count = result.layout_optimization.metrics.view_overlap_count
            if overlap_count == 0:
                report.checks.append(QACheck(
                    name="no_major_overlaps",
                    status=QACheckStatus.PASS,
                    detail="No view overlaps detected",
                ))
            elif overlap_count <= 2:
                report.checks.append(QACheck(
                    name="no_major_overlaps",
                    status=QACheckStatus.WARN,
                    detail=f"{overlap_count} view overlap(s) detected",
                ))
                report.warnings.append(f"{overlap_count} view overlap(s) - consider Layout Optimizer recommendations")
            else:
                report.checks.append(QACheck(
                    name="no_major_overlaps",
                    status=QACheckStatus.FAIL,
                    detail=f"{overlap_count} view overlaps - drawing will be unreadable",
                ))
                report.errors.append(f"{overlap_count} view overlaps detected")
        else:
            report.checks.append(QACheck(
                name="no_major_overlaps",
                status=QACheckStatus.WARN,
                detail="Layout optimization not run",
            ))

    def _check_no_duplicate_marks(self, result: DrawingBuildResult, report: QAReport) -> None:
        if not result.part_mark_report:
            report.checks.append(QACheck(
                name="no_duplicate_marks",
                status=QACheckStatus.WARN,
                detail="Part marks not generated",
            ))
            return

        # Check for duplicate marks (after grouping, only representatives survive)
        marks_list = [m.mark for m in result.part_mark_report.marks if not m.grouped]
        duplicates = [m for m in marks_list if marks_list.count(m) > 1]
        if not duplicates:
            report.checks.append(QACheck(
                name="no_duplicate_marks",
                status=QACheckStatus.PASS,
                detail=f"{len(marks_list)} unique marks",
            ))
        else:
            unique_dups = list(set(duplicates))
            report.checks.append(QACheck(
                name="no_duplicate_marks",
                status=QACheckStatus.WARN,
                detail=f"{len(unique_dups)} duplicate mark(s) found",
            ))
            report.warnings.append(f"Duplicate marks: {unique_dups[:3]}")

    def _check_parts_classified(self, result: DrawingBuildResult, report: QAReport) -> None:
        plan = result.plan
        if plan.has_unknown_parts:
            report.checks.append(QACheck(
                name="parts_classified",
                status=QACheckStatus.WARN,
                detail="Some parts have unknown prefixes",
            ))
            report.warnings.append("Unknown part prefixes detected - use Unknown Prefix Manager")
        else:
            report.checks.append(QACheck(
                name="parts_classified",
                status=QACheckStatus.PASS,
                detail="All parts classified successfully",
            ))

    def _check_bolts_marked(self, result: DrawingBuildResult, report: QAReport) -> None:
        if not result.bolt_mark_report:
            report.checks.append(QACheck(
                name="bolts_marked",
                status=QACheckStatus.WARN,
                detail="Bolt marks not generated",
            ))
            return
        bolt_marks_count = len(result.bolt_mark_report.marks)
        if bolt_marks_count > 0:
            report.checks.append(QACheck(
                name="bolts_marked",
                status=QACheckStatus.PASS,
                detail=f"{bolt_marks_count} bolt mark(s) generated",
            ))
        else:
            report.checks.append(QACheck(
                name="bolts_marked",
                status=QACheckStatus.WARN,
                detail="No bolt marks (assembly may have no bolts)",
            ))

    def _check_required_dimensions_exist(self, result: DrawingBuildResult, report: QAReport) -> None:
        dims_count = len(result.dimensions)
        hole_dims_count = len(result.hole_dimension_report.all_dimensions) if result.hole_dimension_report else 0
        total_dims = dims_count + hole_dims_count

        if total_dims >= 6:
            report.checks.append(QACheck(
                name="required_dimensions_exist",
                status=QACheckStatus.PASS,
                detail=f"{total_dims} dimensions planned ({dims_count} main + {hole_dims_count} hole)",
            ))
        elif total_dims >= 1:
            report.checks.append(QACheck(
                name="required_dimensions_exist",
                status=QACheckStatus.WARN,
                detail=f"Only {total_dims} dimension(s) - check Rule profile",
            ))
            report.warnings.append("Few dimensions planned - verify Rule profile dimension toggles")
        else:
            report.checks.append(QACheck(
                name="required_dimensions_exist",
                status=QACheckStatus.FAIL,
                detail="No dimensions planned",
            ))
            report.errors.append("No dimensions were planned")

    def _check_table_exists(self, result: DrawingBuildResult, report: QAReport) -> None:
        if result.parts_table and result.parts_table.enabled and result.parts_table.rows:
            report.checks.append(QACheck(
                name="table_exists",
                status=QACheckStatus.PASS,
                detail=f"Parts table with {len(result.parts_table.rows)} rows",
            ))
        elif result.parts_table and result.parts_table.enabled:
            report.checks.append(QACheck(
                name="table_exists",
                status=QACheckStatus.WARN,
                detail="Table enabled but has 0 rows",
            ))
            report.warnings.append("Parts table is empty")
        else:
            report.checks.append(QACheck(
                name="table_exists",
                status=QACheckStatus.WARN,
                detail="Parts table disabled",
            ))

    def _check_title_block_exists(self, result: DrawingBuildResult, report: QAReport) -> None:
        if result.title_block and result.title_block.enabled:
            field_count = len(result.title_block.values)
            report.checks.append(QACheck(
                name="title_block_exists",
                status=QACheckStatus.PASS,
                detail=f"Title block with {field_count} fields",
            ))
        else:
            report.checks.append(QACheck(
                name="title_block_exists",
                status=QACheckStatus.WARN,
                detail="Title block disabled",
            ))

    def _check_paper_size_valid(self, result: DrawingBuildResult, report: QAReport) -> None:
        plan = result.plan
        valid_papers = {"A4", "A3", "A2", "A1"}
        if plan.paper_size in valid_papers:
            report.checks.append(QACheck(
                name="paper_size_valid",
                status=QACheckStatus.PASS,
                detail=f"Paper size: {plan.paper_size}",
            ))
        else:
            report.checks.append(QACheck(
                name="paper_size_valid",
                status=QACheckStatus.FAIL,
                detail=f"Invalid paper size: {plan.paper_size}",
            ))
            report.errors.append(f"Invalid paper size: {plan.paper_size}")

    def _check_scale_valid(self, result: DrawingBuildResult, report: QAReport) -> None:
        plan = result.plan
        valid_scales = {"1:5", "1:10", "1:15", "1:20", "1:25", "1:30", "1:40", "1:50", "1:75", "1:100"}
        if plan.scale in valid_scales:
            report.checks.append(QACheck(
                name="scale_valid",
                status=QACheckStatus.PASS,
                detail=f"Scale: {plan.scale}",
            ))
        else:
            report.checks.append(QACheck(
                name="scale_valid",
                status=QACheckStatus.FAIL,
                detail=f"Invalid scale: {plan.scale}",
            ))
            report.errors.append(f"Invalid scale: {plan.scale}")

    def _check_density_acceptable(self, result: DrawingBuildResult, report: QAReport) -> None:
        if not result.density_report:
            report.checks.append(QACheck(
                name="density_acceptable",
                status=QACheckStatus.WARN,
                detail="Density analysis not run",
            ))
            return

        density = result.density_report
        if density.tier == "low":
            report.checks.append(QACheck(
                name="density_acceptable",
                status=QACheckStatus.PASS,
                detail=f"Low density ({density.score:.0f}/100)",
            ))
        elif density.tier == "medium":
            report.checks.append(QACheck(
                name="density_acceptable",
                status=QACheckStatus.WARN,
                detail=f"Medium density ({density.score:.0f}/100) - consider recommendations",
            ))
            report.warnings.append("Medium drawing density - review recommendations")
        else:
            report.checks.append(QACheck(
                name="density_acceptable",
                status=QACheckStatus.WARN,
                detail=f"High density ({density.score:.0f}/100) - drawing may be cluttered",
            ))
            report.warnings.append("High drawing density - increase paper or reduce annotations")

    def _check_unknown_prefixes_managed(self, result: DrawingBuildResult, report: QAReport) -> None:
        plan = result.plan
        if not plan.has_unknown_parts:
            report.checks.append(QACheck(
                name="unknown_prefixes_managed",
                status=QACheckStatus.PASS,
                detail="No unknown prefixes",
            ))
        else:
            # Check if there are any unknown_parts in the classification
            unknown_count = 0
            if (result.part_mark_report and
                result.part_mark_report.marks):
                from core.part_classifier import PartCategory
                unknown_count = sum(
                    1 for m in result.part_mark_report.marks
                    if m.category == PartCategory.UNKNOWN
                )
            if unknown_count > 0:
                report.checks.append(QACheck(
                    name="unknown_prefixes_managed",
                    status=QACheckStatus.WARN,
                    detail=f"{unknown_count} unknown part prefix(es) detected",
                ))
                report.warnings.append(
                    f"{unknown_count} unknown prefix(es) - use Unknown Prefix Manager to add rules"
                )
            else:
                report.checks.append(QACheck(
                    name="unknown_prefixes_managed",
                    status=QACheckStatus.PASS,
                    detail="Unknown prefixes handled",
                ))


__all__ = [
    "QACheckStatus",
    "QACheck",
    "QAReport",
    "DrawingQA",
]
