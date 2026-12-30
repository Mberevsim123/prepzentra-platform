from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.exceptions import Forbidden
from app.core.schemas import Page, PageParams
from app.modules.academic import service
from app.modules.academic.schemas import (
    AcademicEvidenceIn,
    AcademicEvidenceOut,
    AcademicInstitutionIn,
    AcademicInstitutionOut,
    AcademicInstitutionUpdate,
    AcademicProgrammeIn,
    AcademicProgrammeOut,
    AcademicProgrammeUpdate,
    AcademicUnitIn,
    AcademicUnitOut,
    AcademicUnitUpdate,
    AdminExaminationOut,
    AdmissionRequirementIn,
    AdmissionRequirementOut,
    AdmissionRuleSelectionCheckOut,
    AdmissionRuleSetIn,
    AdmissionRuleSetOut,
    AssociationIn,
    AssociationOut,
    BodyIn,
    BodyOut,
    BodyUpdate,
    CombinationDependencyInspectionOut,
    CombinationExaminationIn,
    CombinationExaminationOut,
    CombinationRevalidationOut,
    CombinationSnapshotMemberOut,
    CombinationSnapshotOut,
    CountryIn,
    CountryOut,
    CountryUpdate,
    ExaminationIn,
    ExaminationSubjectOut,
    ExaminationUpdate,
    ProgrammeOfferingIn,
    ProgrammeOfferingOut,
    ProgrammeOfferingUpdate,
    RequirementSelectionCheckOut,
    SubjectCombinationIn,
    SubjectCombinationOut,
    SubtopicIn,
    SubtopicOut,
    SyllabusIn,
    SyllabusOut,
    SyllabusSnapshotOut,
    SyllabusSnapshotSubtopicOut,
    SyllabusSnapshotTopicOut,
    SyllabusSubtopicOut,
    SyllabusTopicOut,
    TopicIn,
    TopicOut,
)

admin_router = APIRouter(prefix="/admin/academic", tags=["admin: academic catalogue"])


def require_evidence_permission(permission: str):
    async def dependency(principal: Principal = Depends(require_permission(permission))) -> Principal:
        if not principal.session.mfa_required or principal.session.mfa_verified_at is None:
            raise Forbidden("MFA is required for academic evidence.", code="MFA_ENROLLMENT_REQUIRED")
        return principal

    return dependency


class AcademicAdministrationRoutes:
    @staticmethod
    @admin_router.get("/evidence", response_model=Page[AcademicEvidenceOut])
    async def list_academic_evidence(
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_list(db, params)

    @staticmethod
    @admin_router.get(
        "/admission-rule-sets",
        response_model=Page[AdmissionRuleSetOut],
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-read permission and verified MFA required."},
        },
    )
    async def list_admission_rule_sets(
        params: PageParams = Depends(),
        requirement_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_sets(db, params, requirement_id)

    @staticmethod
    @admin_router.post(
        "/admission-rule-sets",
        response_model=AdmissionRuleSetOut,
        status_code=201,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-submit permission and verified MFA required."},
            404: {"description": "Requirement or subject not found."},
            409: {"description": "Inactive or unapproved prerequisites or duplicate version."},
        },
    )
    async def create_admission_rule_set(
        body: AdmissionRuleSetIn,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.submit")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_set_service.create(
            db, body.model_dump(mode="json", exclude_none=True), principal.user.id
        )

    @staticmethod
    @admin_router.post(
        "/admission-rule-sets/{item_id}/approve",
        response_model=AdmissionRuleSetOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Review permission, verified MFA and independent reviewer required."},
            404: {"description": "Rule set or referenced subject not found."},
            409: {"description": "Invalid state or stale requirement, evidence or subjects."},
        },
    )
    async def approve_admission_rule_set(
        item_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_set_service.transition(
            db, item_id, principal.user.id, archive=False
        )

    @staticmethod
    @admin_router.post(
        "/admission-rule-sets/{item_id}/archive",
        response_model=AdmissionRuleSetOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-review permission and verified MFA required."},
            404: {"description": "Rule set not found."},
            409: {"description": "Only an approved rule set can be archived."},
        },
    )
    async def archive_admission_rule_set(
        item_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_set_service.transition(
            db, item_id, principal.user.id, archive=True
        )

    @staticmethod
    @admin_router.post(
        "/admission-rule-sets/{item_id}/select",
        response_model=AdmissionRuleSetOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Verified MFA, review permission and independent selector required."},
            404: {"description": "Rule set or referenced subject not found."},
            409: {"description": "Invalid state, conflicting selection or stale prerequisites."},
        },
    )
    async def select_admission_rule_set(
        item_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_set_service.select(db, item_id, principal.user.id, clear=False)

    @staticmethod
    @admin_router.post(
        "/admission-rule-sets/{item_id}/clear-selection",
        response_model=AdmissionRuleSetOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Verified MFA and review permission required."},
            404: {"description": "Rule set not found."},
            409: {"description": "Rule set is not selected."},
        },
    )
    async def clear_admission_rule_set_selection(
        item_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_set_service.select(db, item_id, principal.user.id, clear=True)

    @staticmethod
    @admin_router.get(
        "/admission-rule-sets/{item_id}/selected-check",
        response_model=AdmissionRuleSelectionCheckOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Verified MFA and evidence-read permission required."},
            404: {"description": "Rule set or referenced subject not found."},
            409: {"description": "Rule is not selected or its prerequisites are stale."},
        },
    )
    async def check_admission_rule_set_selection(
        item_id: uuid.UUID,
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_rule_set_service.check_selection(db, item_id)

    @staticmethod
    @admin_router.post("/evidence", response_model=AcademicEvidenceOut, status_code=201)
    async def create_academic_evidence(
        body: AcademicEvidenceIn,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.submit")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_service.create(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.post("/evidence/{evidence_id}/attest", response_model=AcademicEvidenceOut)
    async def attest_academic_evidence(
        evidence_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_service.transition(
            db, evidence_id, principal.user.id, withdraw=False
        )

    @staticmethod
    @admin_router.post("/evidence/{evidence_id}/withdraw", response_model=AcademicEvidenceOut)
    async def withdraw_academic_evidence(
        evidence_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_evidence_service.transition(
            db, evidence_id, principal.user.id, withdraw=True
        )

    @staticmethod
    @admin_router.get("/combination-examinations", response_model=Page[CombinationExaminationOut])
    async def list_combination_examinations(
        params: PageParams = Depends(),
        combination_id: uuid.UUID | None = None,
        examination_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.combination_examinations(db, params, combination_id, examination_id)

    @staticmethod
    @admin_router.get(
        "/combination-examinations/{link_id}/current-check",
        response_model=CombinationRevalidationOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-read permission and verified MFA required."},
            404: {"description": "Examination link not found."},
            409: {"description": "A selection, dependency, snapshot or evidence check failed."},
        },
    )
    async def check_combination_examination(
        link_id: uuid.UUID,
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.check_combination_examination(db, link_id)

    @staticmethod
    @admin_router.get(
        "/combination-examinations/{link_id}/selected-scope-check",
        response_model=CombinationRevalidationOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-read permission and verified MFA required."},
            404: {"description": "Examination link not found."},
            409: {"description": "Selection, scope, dependency or evidence check failed."},
        },
    )
    async def check_selected_combination_scope(
        link_id: uuid.UUID,
        offering_id: uuid.UUID,
        cycle: str = Query(min_length=1, max_length=80),
        entry_route: str = Query(min_length=1, max_length=80),
        examination_id: uuid.UUID = Query(),
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.check_selected_combination_scope(
            db,
            link_id,
            offering_id=offering_id,
            cycle=cycle,
            entry_route=entry_route,
            examination_id=examination_id,
        )

    @staticmethod
    @admin_router.post("/combination-examinations", response_model=CombinationExaminationOut, status_code=201)
    async def create_combination_examination(
        body: CombinationExaminationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_combination_examination(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.get(
        "/combination-examinations/{link_id}/dependencies", response_model=CombinationDependencyInspectionOut
    )
    async def inspect_combination_dependencies(
        link_id: uuid.UUID,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.combination_dependency_inspection(db, link_id)

    @staticmethod
    @admin_router.post(
        "/combination-examinations/{link_id}/approve", response_model=CombinationExaminationOut
    )
    async def approve_combination_examination(
        link_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.transition_combination_examination(db, link_id, principal.user.id, archive=False)

    @staticmethod
    @admin_router.post(
        "/combination-examinations/{link_id}/select",
        response_model=CombinationExaminationOut,
        responses={
            401: {"description": "Authentication required."},
            403: {
                "description": "Evidence-review permission, verified MFA and an independent selector required."
            },
            404: {"description": "Examination link not found."},
            409: {"description": "Invalid state, stale prerequisites or another selected version."},
        },
    )
    async def select_combination_examination(
        link_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.select_combination_examination(db, link_id, principal.user.id, clear=False)

    @staticmethod
    @admin_router.post(
        "/combination-examinations/{link_id}/clear-selection",
        response_model=CombinationExaminationOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-review permission and verified MFA required."},
            404: {"description": "Examination link not found."},
            409: {"description": "The link is not selected."},
        },
    )
    async def clear_combination_examination_selection(
        link_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.select_combination_examination(db, link_id, principal.user.id, clear=True)

    @staticmethod
    @admin_router.post(
        "/combination-examinations/{link_id}/archive", response_model=CombinationExaminationOut
    )
    async def archive_combination_examination(
        link_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.transition_combination_examination(db, link_id, principal.user.id, archive=True)

    @staticmethod
    @admin_router.get("/subject-combinations", response_model=Page[SubjectCombinationOut])
    async def list_subject_combinations(
        params: PageParams = Depends(),
        requirement_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.subject_combinations(db, params, requirement_id)

    @staticmethod
    @admin_router.get(
        "/subject-combinations/{combination_id}/snapshot", response_model=CombinationSnapshotOut
    )
    async def get_combination_snapshot(
        combination_id: uuid.UUID,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.combination_snapshot(db, combination_id)

    @staticmethod
    @admin_router.get(
        "/subject-combinations/{combination_id}/snapshot/members",
        response_model=Page[CombinationSnapshotMemberOut],
    )
    async def list_combination_snapshot_members(
        combination_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.combination_snapshot_members(db, params, combination_id)

    @staticmethod
    @admin_router.post("/subject-combinations", response_model=SubjectCombinationOut, status_code=201)
    async def create_subject_combination(
        body: SubjectCombinationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_subject_combination(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.post("/subject-combinations/{combination_id}/approve", response_model=SubjectCombinationOut)
    async def approve_subject_combination(
        combination_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.transition_subject_combination(
            db, combination_id, principal.user.id, archive=False
        )

    @staticmethod
    @admin_router.post("/subject-combinations/{combination_id}/archive", response_model=SubjectCombinationOut)
    async def archive_subject_combination(
        combination_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.transition_subject_combination(
            db, combination_id, principal.user.id, archive=True
        )

    @staticmethod
    @admin_router.get("/admission-requirements", response_model=Page[AdmissionRequirementOut])
    async def list_admission_requirements(
        params: PageParams = Depends(),
        offering_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_requirements(db, params, offering_id)

    @staticmethod
    @admin_router.post("/admission-requirements", response_model=AdmissionRequirementOut, status_code=201)
    async def create_admission_requirement(
        body: AdmissionRequirementIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_admission_requirement(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.post(
        "/admission-requirements/{requirement_id}/approve", response_model=AdmissionRequirementOut
    )
    async def approve_admission_requirement(
        requirement_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_requirement_service.transition(
            db, requirement_id, principal.user.id, archive=False
        )

    @staticmethod
    @admin_router.get(
        "/admission-requirements/{requirement_id}/selection-check",
        response_model=RequirementSelectionCheckOut,
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "Evidence-read permission and verified MFA required."},
            404: {"description": "Admission requirement not found."},
            409: {"description": "Selection, parent status or current evidence check failed."},
        },
    )
    async def check_requirement_selection(
        requirement_id: uuid.UUID,
        _principal: Principal = Depends(require_evidence_permission("academic.evidence.read")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.check_requirement_selection(db, requirement_id)

    @staticmethod
    @admin_router.post(
        "/admission-requirements/{requirement_id}/select", response_model=AdmissionRequirementOut
    )
    async def select_admission_requirement(
        requirement_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.select_admission_requirement(db, requirement_id, principal.user.id, clear=False)

    @staticmethod
    @admin_router.post(
        "/admission-requirements/{requirement_id}/clear-selection", response_model=AdmissionRequirementOut
    )
    async def clear_admission_requirement_selection(
        requirement_id: uuid.UUID,
        principal: Principal = Depends(require_evidence_permission("academic.evidence.review")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.select_admission_requirement(db, requirement_id, principal.user.id, clear=True)

    @staticmethod
    @admin_router.post(
        "/admission-requirements/{requirement_id}/archive", response_model=AdmissionRequirementOut
    )
    async def archive_admission_requirement(
        requirement_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.admission_requirement_service.transition(
            db, requirement_id, principal.user.id, archive=True
        )

    @staticmethod
    @admin_router.get("/programme-offerings", response_model=Page[ProgrammeOfferingOut])
    async def list_programme_offerings(
        params: PageParams = Depends(),
        institution_id: uuid.UUID | None = None,
        programme_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.programme_offerings(db, params, institution_id, programme_id)

    @staticmethod
    @admin_router.post("/programme-offerings", response_model=ProgrammeOfferingOut, status_code=201)
    async def create_programme_offering(
        body: ProgrammeOfferingIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_programme_offering(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/programme-offerings/{offering_id}", response_model=ProgrammeOfferingOut)
    async def update_programme_offering(
        offering_id: uuid.UUID,
        body: ProgrammeOfferingUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update_programme_offering(
            db, offering_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/programmes", response_model=Page[AcademicProgrammeOut])
    async def list_academic_programmes(
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_programmes(db, params)

    @staticmethod
    @admin_router.post("/programmes", response_model=AcademicProgrammeOut, status_code=201)
    async def create_academic_programme(
        body: AcademicProgrammeIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_academic_programme(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/programmes/{programme_id}", response_model=AcademicProgrammeOut)
    async def update_academic_programme(
        programme_id: uuid.UUID,
        body: AcademicProgrammeUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update_academic_programme(
            db, programme_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/units", response_model=Page[AcademicUnitOut])
    async def list_academic_units(
        params: PageParams = Depends(),
        institution_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_units(db, params, institution_id)

    @staticmethod
    @admin_router.post("/units", response_model=AcademicUnitOut, status_code=201)
    async def create_academic_unit(
        body: AcademicUnitIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_academic_unit(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/units/{unit_id}", response_model=AcademicUnitOut)
    async def update_academic_unit(
        unit_id: uuid.UUID,
        body: AcademicUnitUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update_academic_unit(
            db, unit_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/institutions", response_model=Page[AcademicInstitutionOut])
    async def list_academic_institutions(
        params: PageParams = Depends(),
        country_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.academic_institutions(db, params, country_id)

    @staticmethod
    @admin_router.post("/institutions", response_model=AcademicInstitutionOut, status_code=201)
    async def create_academic_institution(
        body: AcademicInstitutionIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create_academic_institution(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/institutions/{institution_id}", response_model=AcademicInstitutionOut)
    async def update_academic_institution(
        institution_id: uuid.UUID,
        body: AcademicInstitutionUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update_academic_institution(
            db, institution_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/syllabus-versions", response_model=Page[SyllabusOut])
    async def list_syllabus_versions(
        params: PageParams = Depends(),
        examination_id: uuid.UUID | None = None,
        subject_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_versions(db, params, examination_id, subject_id)

    @staticmethod
    @admin_router.post("/syllabus-versions", response_model=SyllabusOut, status_code=201)
    async def create_syllabus_version(
        body: SyllabusIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_service.create(db, body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.get("/syllabus-versions/{syllabus_id}/topics", response_model=Page[SyllabusTopicOut])
    async def list_syllabus_topics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_topics(db, params, syllabus_id)

    @staticmethod
    @admin_router.get("/syllabus-versions/{syllabus_id}/snapshot", response_model=SyllabusSnapshotOut)
    async def get_syllabus_snapshot(
        syllabus_id: uuid.UUID,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_snapshot(db, syllabus_id)

    @staticmethod
    @admin_router.get(
        "/syllabus-versions/{syllabus_id}/snapshot/topics", response_model=Page[SyllabusSnapshotTopicOut]
    )
    async def list_syllabus_snapshot_topics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_snapshot_topics(db, params, syllabus_id)

    @staticmethod
    @admin_router.get(
        "/syllabus-versions/{syllabus_id}/snapshot/subtopics",
        response_model=Page[SyllabusSnapshotSubtopicOut],
    )
    async def list_syllabus_snapshot_subtopics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        topic_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_snapshot_subtopics(db, params, syllabus_id, topic_id)

    @staticmethod
    @admin_router.get("/syllabus-versions/{syllabus_id}/subtopics", response_model=Page[SyllabusSubtopicOut])
    async def list_syllabus_subtopics(
        syllabus_id: uuid.UUID,
        params: PageParams = Depends(),
        topic_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_subtopics(db, params, syllabus_id, topic_id)

    @staticmethod
    @admin_router.put(
        "/syllabus-versions/{syllabus_id}/topics/{topic_id}/subtopics/{subtopic_id}", status_code=204
    )
    async def add_syllabus_subtopic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        subtopic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_subtopic(
            db, syllabus_id, topic_id, subtopic_id, principal.user.id, remove=False
        )

    @staticmethod
    @admin_router.delete(
        "/syllabus-versions/{syllabus_id}/topics/{topic_id}/subtopics/{subtopic_id}", status_code=204
    )
    async def remove_syllabus_subtopic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        subtopic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_subtopic(
            db, syllabus_id, topic_id, subtopic_id, principal.user.id, remove=True
        )

    @staticmethod
    @admin_router.put("/syllabus-versions/{syllabus_id}/topics/{topic_id}", status_code=204)
    async def add_syllabus_topic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_topic(
            db, syllabus_id, topic_id, principal.user.id, remove=False
        )

    @staticmethod
    @admin_router.delete("/syllabus-versions/{syllabus_id}/topics/{topic_id}", status_code=204)
    async def remove_syllabus_topic(
        syllabus_id: uuid.UUID,
        topic_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        await service.syllabus_service.change_topic(db, syllabus_id, topic_id, principal.user.id, remove=True)

    @staticmethod
    @admin_router.post("/syllabus-versions/{syllabus_id}/approve", response_model=SyllabusOut)
    async def approve_syllabus(
        syllabus_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_service.transition(db, syllabus_id, principal.user.id, archive=False)

    @staticmethod
    @admin_router.post("/syllabus-versions/{syllabus_id}/archive", response_model=SyllabusOut)
    async def archive_syllabus(
        syllabus_id: uuid.UUID,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.syllabus_service.transition(db, syllabus_id, principal.user.id, archive=True)

    @staticmethod
    @admin_router.get("/topics", response_model=Page[TopicOut])
    async def admin_topics(
        params: PageParams = Depends(),
        subject_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.topics(db, params, active_only=False, subject_id=subject_id)

    @staticmethod
    @admin_router.post("/topics", response_model=TopicOut, status_code=201)
    async def create_topic(
        body: TopicIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "topic", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/topics/{topic_id}", response_model=TopicOut)
    async def update_topic(
        topic_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "topic", topic_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/subtopics", response_model=Page[SubtopicOut])
    async def admin_subtopics(
        params: PageParams = Depends(),
        topic_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.subtopics(db, params, active_only=False, topic_id=topic_id)

    @staticmethod
    @admin_router.post("/subtopics", response_model=SubtopicOut, status_code=201)
    async def create_subtopic(
        body: SubtopicIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "subtopic", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/subtopics/{subtopic_id}", response_model=SubtopicOut)
    async def update_subtopic(
        subtopic_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "subtopic", subtopic_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/subjects", response_model=Page[BodyOut])
    async def admin_subjects(
        params: PageParams = Depends(),
        examination_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.subjects(db, params, active_only=False, examination_id=examination_id)

    @staticmethod
    @admin_router.post("/subjects", response_model=BodyOut, status_code=201)
    async def create_subject(
        body: BodyIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "subject", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/subjects/{subject_id}", response_model=BodyOut)
    async def update_subject(
        subject_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "subject", subject_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/examinations/{examination_id}/subjects", response_model=Page[ExaminationSubjectOut])
    async def list_examination_subjects(
        examination_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.examination_subjects(db, params, examination_id)

    @staticmethod
    @admin_router.put(
        "/examinations/{examination_id}/subjects/{subject_id}", response_model=ExaminationSubjectOut
    )
    async def set_examination_subject(
        examination_id: uuid.UUID,
        subject_id: uuid.UUID,
        body: AssociationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.set_examination_subject(
            db, examination_id, subject_id, body.status, principal.user.id
        )

    @staticmethod
    @admin_router.get("/examinations", response_model=Page[AdminExaminationOut])
    async def admin_examinations(
        params: PageParams = Depends(),
        body_id: uuid.UUID | None = None,
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.examinations(db, params, active_only=False, body_id=body_id)

    @staticmethod
    @admin_router.post("/examinations", response_model=AdminExaminationOut, status_code=201)
    async def create_examination(
        body: ExaminationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "examination", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/examinations/{examination_id}", response_model=AdminExaminationOut)
    async def update_examination(
        examination_id: uuid.UUID,
        body: ExaminationUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "examination", examination_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/countries", response_model=Page[CountryOut])
    async def admin_countries(
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.countries(db, params, active_only=False)

    @staticmethod
    @admin_router.post("/countries", response_model=CountryOut, status_code=201)
    async def create_country(
        body: CountryIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "country", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/countries/{country_id}", response_model=CountryOut)
    async def update_country(
        country_id: uuid.UUID,
        body: CountryUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "country", country_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/examination-bodies", response_model=Page[BodyOut])
    async def admin_bodies(
        params: PageParams = Depends(),
        country: str | None = Query(None, pattern=r"^[A-Z]{2}$"),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.bodies(db, params, active_only=False, country_code=country)

    @staticmethod
    @admin_router.post("/examination-bodies", response_model=BodyOut, status_code=201)
    async def create_body(
        body: BodyIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.create(db, "body", body.model_dump(), principal.user.id)

    @staticmethod
    @admin_router.patch("/examination-bodies/{body_id}", response_model=BodyOut)
    async def update_body(
        body_id: uuid.UUID,
        body: BodyUpdate,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.update(
            db, "body", body_id, body.model_dump(exclude_unset=True), principal.user.id
        )

    @staticmethod
    @admin_router.get("/examination-bodies/{body_id}/countries", response_model=Page[AssociationOut])
    async def list_associations(
        body_id: uuid.UUID,
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.associations(db, params, body_id)

    @staticmethod
    @admin_router.put("/examination-bodies/{body_id}/countries/{country_id}", response_model=AssociationOut)
    async def set_association(
        body_id: uuid.UUID,
        country_id: uuid.UUID,
        body: AssociationIn,
        principal: Principal = Depends(require_permission("catalogue.manage")),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.set_association(db, body_id, country_id, body.status, principal.user.id)
