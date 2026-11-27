"""章程修订互斥提案：草稿、联署征集、资格确认、内容审核与议程受理。"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import amendment_services as svc
from ..database import get_db
from ..models import (
    AcceptanceRecord,
    AmendmentGroup,
    AmendmentReviewCase,
    AmendmentTextHistory,
    ContentReviewStatus,
    EligibilitySuspension,
    Endorsement,
    EndorsementMode,
    Person,
    PersonRole,
)
from ..routers.deps import require_auditor, require_secretary, require_shareholder
from ..schemas import (
    AcceptanceRecordOut,
    AmendmentReviewCreateIn,
    AmendmentReviewOut,
    AmendmentReviewResolveIn,
    ContentReviewIn,
    DraftCreateIn,
    DraftIdIn,
    DraftReviseIn,
    EligibilityIn,
    EndorsementOut,
    EndorsementSignIn,
    EndorsementWithdrawIn,
    GroupDeadlineIn,
    TextHistoryOut,
)
from ..security import current_person

router = APIRouter(tags=["章程修订联署"])


def _person_by_code(db: Session, code: str) -> Person:
    person = db.scalar(select(Person).where(Person.code == code))
    if person is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"身份 {code} 不存在")
    return person


def _endorsement_out(e: Endorsement) -> EndorsementOut:
    return EndorsementOut(
        id=e.id, group_id=e.group_id, shareholder=e.shareholder,
        preference=json.loads(e.preference_order),
        bound_revisions=json.loads(e.bound_revisions),
        shares_locked=e.shares_locked, mode=e.mode.value, status=e.status.value,
        status_note=e.status_note, signed_at=e.signed_at, withdrawn_at=e.withdrawn_at,
    )


# ---------------------------------------------------------------- 组与草案查询
@router.get("/api/amendments/groups")
def list_groups(db: Session = Depends(get_db),
                actor: Person = Depends(current_person)) -> list[dict]:
    groups = db.scalars(select(AmendmentGroup).order_by(AmendmentGroup.id)).all()
    out = []
    for g in groups:
        svc.ensure_group_processed(db, g)
        out.append({
            "id": g.id, "code": g.code, "title": g.title, "clause_ref": g.clause_ref,
            "acceptance_threshold": g.acceptance_threshold,
            "deadline": g.deadline, "status": g.status.value,
            "processed_at": g.processed_at,
        })
    db.commit()
    return out


@router.get("/api/amendments/groups/{group_id}/view")
def group_view(group_id: int, db: Session = Depends(get_db),
               actor: Person = Depends(current_person)) -> dict:
    group = svc.get_group_or_404(db, group_id)
    view = svc.build_group_view(db, group)
    return {
        "group": {
            "id": group.id, "code": group.code, "title": group.title,
            "clause_ref": group.clause_ref,
            "acceptance_threshold": group.acceptance_threshold,
            "deadline": group.deadline, "status": group.status.value,
            "processed_at": group.processed_at,
        },
        "drafts": view["drafts"],
        "support": view["support"],
        "register": view["register"],
        "summary": view["summary"],
        "strategy_note": view["strategy_note"],
    }


@router.get("/api/amendments/drafts/{draft_id}/text-history",
            response_model=list[TextHistoryOut])
def text_history(draft_id: int, db: Session = Depends(get_db),
                 _: Person = Depends(current_person)) -> list[TextHistoryOut]:
    draft = svc.get_draft_or_404(db, draft_id)
    rows = db.scalars(
        select(AmendmentTextHistory)
        .where(AmendmentTextHistory.draft_id == draft.id)
        .order_by(AmendmentTextHistory.id)
    ).all()
    return [TextHistoryOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------- 股东：草案
@router.post("/api/amendments/drafts")
def create_draft(body: DraftCreateIn, db: Session = Depends(get_db),
                 actor: Person = Depends(require_shareholder)) -> dict:
    draft = svc.create_draft(db, actor, body.group_id, body.code, body.title, body.text)
    return {"id": draft.id, "code": draft.code, "status": draft.status.value}


@router.post("/api/amendments/drafts/submit")
def submit_draft(body: DraftIdIn, db: Session = Depends(get_db),
                 actor: Person = Depends(require_shareholder)) -> dict:
    draft = svc.submit_draft(db, actor, body.draft_id)
    return {"id": draft.id, "code": draft.code, "status": draft.status.value}


@router.post("/api/amendments/drafts/revise")
def revise_draft(body: DraftReviseIn, db: Session = Depends(get_db),
                 actor: Person = Depends(require_shareholder)) -> dict:
    draft = svc.revise_draft(
        db, actor, body.draft_id, body.new_text, body.change_kind, body.diff_note
    )
    return {
        "id": draft.id, "code": draft.code, "status": draft.status.value,
        "text_revision": draft.text_revision, "content_review": draft.content_review.value,
    }


# ---------------------------------------------------------------- 股东：联署
@router.post("/api/amendments/endorsements", response_model=EndorsementOut)
def sign_endorsement(body: EndorsementSignIn, db: Session = Depends(get_db),
                     actor: Person = Depends(require_shareholder)) -> EndorsementOut:
    try:
        mode = EndorsementMode(body.mode)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mode 只能是 preference_list 或 first_choice_lock")
    endorsement = svc.sign_endorsement(db, actor, body.group_id, body.preference, mode)
    return _endorsement_out(endorsement)


@router.post("/api/amendments/endorsements/withdraw", response_model=EndorsementOut)
def withdraw_endorsement(body: EndorsementWithdrawIn, db: Session = Depends(get_db),
                         actor: Person = Depends(require_shareholder)) -> EndorsementOut:
    return _endorsement_out(svc.withdraw_endorsement(db, actor, body.group_id))


@router.get("/api/amendments/endorsements", response_model=list[EndorsementOut])
def list_endorsements(group_id: int | None = None, db: Session = Depends(get_db),
                      actor: Person = Depends(current_person)) -> list[EndorsementOut]:
    """股东仅见自己的联署（含失效/撤回留痕）；秘书与复核可见全组。"""
    stmt = select(Endorsement)
    if actor.role in (PersonRole.secretary, PersonRole.auditor):
        if group_id is not None:
            stmt = stmt.where(Endorsement.group_id == group_id)
    else:
        stmt = stmt.where(Endorsement.shareholder_id == actor.id)
        if group_id is not None:
            stmt = stmt.where(Endorsement.group_id == group_id)
    rows = db.scalars(stmt.order_by(Endorsement.id)).all()
    return [_endorsement_out(e) for e in rows]


# ---------------------------------------------------------------- 秘书：审核/资格/截止
@router.post("/api/secretary/amendments/content-review")
def content_review(body: ContentReviewIn, db: Session = Depends(get_db),
                   actor: Person = Depends(require_secretary)) -> dict:
    try:
        verdict = ContentReviewStatus(body.verdict)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "审核结论只能是 passed 或 rejected")
    draft = svc.review_content(db, actor, body.draft_id, verdict, body.note)
    return {"id": draft.id, "content_review": draft.content_review.value}


@router.post("/api/secretary/amendments/eligibility")
def eligibility(body: EligibilityIn, db: Session = Depends(get_db),
                actor: Person = Depends(require_secretary)) -> dict:
    group = svc.lock_group(db, body.group_id)
    target = _person_by_code(db, body.person_code)
    rec = svc.set_eligibility(db, actor, group, target, body.suspend, body.reason)
    return {"ok": True, "active": rec.active if rec else False}


@router.get("/api/amendments/groups/{group_id}/eligibility")
def list_eligibility(group_id: int, db: Session = Depends(get_db),
                     _: Person = Depends(current_person)) -> list[dict]:
    svc.get_group_or_404(db, group_id)
    rows = db.scalars(
        select(EligibilitySuspension)
        .where(EligibilitySuspension.group_id == group_id)
        .order_by(EligibilitySuspension.id)
    ).all()
    return [
        {
            "id": r.id, "person_id": r.person_id, "person_code": r.person.code,
            "person_name": r.person.name, "reason": r.reason, "active": r.active,
            "suspended_at": r.suspended_at, "restored_at": r.restored_at,
        }
        for r in rows
    ]


@router.post("/api/secretary/amendments/deadline")
def adjust_deadline(body: GroupDeadlineIn, db: Session = Depends(get_db),
                    actor: Person = Depends(require_secretary)) -> dict:
    group = svc.lock_group(db, body.group_id)
    updated = svc.adjust_group_deadline(db, actor, group, body.new_deadline)
    return {"id": updated.id, "deadline": updated.deadline, "status": updated.status.value}


@router.get("/api/secretary/amendments/acceptance-records",
            response_model=list[AcceptanceRecordOut])
def acceptance_records(group_id: int, db: Session = Depends(get_db),
                       _: Person = Depends(require_auditor)) -> list[AcceptanceRecordOut]:
    """复核端只读核验受理记录；记录在截止后定格，不被复核改写。"""
    svc.get_group_or_404(db, group_id)
    rows = db.scalars(
        select(AcceptanceRecord)
        .where(AcceptanceRecord.group_id == group_id)
        .order_by(AcceptanceRecord.id)
    ).all()
    out = []
    for r in rows:
        out.append(AcceptanceRecordOut(
            id=r.id, group_id=r.group_id, draft_id=r.draft_id,
            first_choice_shares=r.first_choice_shares,
            first_choice_supporters=r.first_choice_supporters,
            arranged_shares=r.arranged_shares,
            arranged_supporters=r.arranged_supporters,
            arranged_assignments=json.loads(r.arranged_assignments_json),
            content_ready=r.content_ready, endorsement_ready=r.endorsement_ready,
            register_ready=r.register_ready,
            missing_reasons=json.loads(r.missing_reasons),
            decision=r.decision.value,
        ))
    return out


# ---------------------------------------------------------------- 截止后复核
@router.post("/api/amendments/reviews", response_model=AmendmentReviewOut)
def create_review(body: AmendmentReviewCreateIn, db: Session = Depends(get_db),
                  actor: Person = Depends(current_person)) -> AmendmentReviewOut:
    case = svc.create_amendment_review(
        db, actor, body.group_id, body.draft_id, body.title, body.detail
    )
    return AmendmentReviewOut.model_validate(case)


@router.post("/api/amendments/reviews/resolve", response_model=AmendmentReviewOut)
def resolve_review(body: AmendmentReviewResolveIn, db: Session = Depends(get_db),
                   actor: Person = Depends(require_auditor)) -> AmendmentReviewOut:
    case = db.get(AmendmentReviewCase, body.case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "复核案件不存在")
    return AmendmentReviewOut.model_validate(
        svc.resolve_amendment_review(db, actor, case, body.resolution)
    )


@router.get("/api/amendments/reviews", response_model=list[AmendmentReviewOut])
def list_reviews(group_id: int | None = None, db: Session = Depends(get_db),
                 actor: Person = Depends(current_person)) -> list[AmendmentReviewOut]:
    stmt = select(AmendmentReviewCase)
    if actor.role not in (PersonRole.secretary, PersonRole.auditor):
        stmt = stmt.where(AmendmentReviewCase.requester_id == actor.id)
    if group_id is not None:
        stmt = stmt.where(AmendmentReviewCase.group_id == group_id)
    rows = db.scalars(stmt.order_by(AmendmentReviewCase.id)).all()
    return [AmendmentReviewOut.model_validate(c) for c in rows]
