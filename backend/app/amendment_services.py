"""章程修订互斥提案的联署征集与受理办理（全部为虚构规则）。

核心不变量
----------
1. 同一联署组内，每名股东只能用其本次名册的**全部份额**支持一份候选提案：
   不拆分、不跨提案重复计；组内已安排份额之和守恒，不可能出现双花。
2. 联署绑定草案的确切文本版本：实质修改使旧联署失效、须股东重新确认；
   排版修复只留差异记录，自动续绑新版本且含义不变。
3. 内容审核、联署有效性、名册资格各有独立状态；任何一项未齐不得进入正式议程。
4. 秘书不得代填股东未同意的备选；截止集中安排只在股东已签署的有序清单内进行。
5. 截止后只出复核案件，原受理记录保留，不静默挪动已使用的联署。

组织方式（含业务理由）
----------------------
本系统以**截止集中安排**为受理办理口径：在不违背任何已同意意愿的前提下，按股东
签署的偏好序次贪心安排，使尽可能多的互斥候选达到受理线；同时全程并列展示
**立即锁定首选**口径的达标数与首选保留率。系统不宣称两种目标同时最优。
"""

from __future__ import annotations

import json
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    AcceptanceDecision,
    AcceptanceRecord,
    AmendmentDraft,
    AmendmentDraftStatus,
    AmendmentGroup,
    AmendmentGroupStatus,
    AmendmentRegisterEntry,
    AmendmentReviewCase,
    AmendmentTextHistory,
    ContentReviewStatus,
    EligibilitySuspension,
    Endorsement,
    EndorsementMode,
    EndorsementStatus,
    Person,
    PersonRole,
    ReviewStatus,
    utcnow,
)
from .services import add_note, deny

# ---------------------------------------------------------------- 基础读取
def lock_group(db: Session, group_id: int) -> AmendmentGroup:
    group = db.scalar(
        select(AmendmentGroup).where(AmendmentGroup.id == group_id).with_for_update()
    )
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "联署组不存在")
    return group


def get_group_or_404(db: Session, group_id: int) -> AmendmentGroup:
    group = db.get(AmendmentGroup, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "联署组不存在")
    return group


def get_draft_or_404(db: Session, draft_id: int) -> AmendmentDraft:
    draft = db.get(AmendmentDraft, draft_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "章程修订草案不存在")
    return draft


def group_drafts(db: Session, group_id: int) -> list[AmendmentDraft]:
    return list(
        db.scalars(
            select(AmendmentDraft)
            .where(AmendmentDraft.group_id == group_id)
            .order_by(AmendmentDraft.code)
        ).all()
    )


def register_map(db: Session, group_id: int) -> dict[int, int]:
    rows = db.scalars(
        select(AmendmentRegisterEntry).where(AmendmentRegisterEntry.group_id == group_id)
    ).all()
    return {r.person_id: r.shares for r in rows}


def suspended_set(db: Session, group_id: int) -> set[int]:
    return set(
        db.scalars(
            select(EligibilitySuspension.person_id).where(
                EligibilitySuspension.group_id == group_id,
                EligibilitySuspension.active.is_(True),
            )
        ).all()
    )


def active_endorsement(
    db: Session, group_id: int, shareholder_id: int, for_update: bool = True
) -> Endorsement | None:
    stmt = select(Endorsement).where(
        Endorsement.group_id == group_id,
        Endorsement.shareholder_id == shareholder_id,
        Endorsement.status == EndorsementStatus.active,
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def is_group_due(group: AmendmentGroup, at: datetime | None = None) -> bool:
    moment = at or utcnow()
    deadline = group.deadline
    if deadline.tzinfo is None:
        from datetime import timezone

        deadline = deadline.replace(tzinfo=timezone.utc)
    return moment >= deadline


def ensure_group_processed(db: Session, group: AmendmentGroup) -> bool:
    """惰性受理：截止后第一次读取即按集中安排口径办理并定格。

    重新以 FOR UPDATE 取组行，保证并发的首次读取只有一个事务执行受理办理，
    其余事务在锁后看到 processed 直接返回，配合受理记录唯一约束兜底。
    """
    locked = db.scalar(
        select(AmendmentGroup)
        .where(AmendmentGroup.id == group.id)
        .with_for_update()
    )
    if locked is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "联署组不存在")
    if locked.status == AmendmentGroupStatus.collecting and is_group_due(locked):
        process_group(db, locked)
        group.status = locked.status
        group.processed_at = locked.processed_at
        return True
    return False


def _ensure_open(db: Session, group: AmendmentGroup, endpoint: str,
                 actor: Person, payload: dict) -> None:
    if group.status == AmendmentGroupStatus.processed or is_group_due(group):
        deny(
            db, endpoint, "GROUP_PROCESSED",
            f"联署组 {group.code} 已截止并完成受理办理，此后只可提出复核案件，"
            "原受理记录保留，不能新增/撤回联署或修改文本",
            status.HTTP_409_CONFLICT, actor=actor, group_id=group.id, payload=payload,
        )


# ---------------------------------------------------------------- 草案与文本
def create_draft(
    db: Session, actor: Person, group_id: int, code: str, title: str, text: str
) -> AmendmentDraft:
    group = lock_group(db, group_id)
    payload = {"group_id": group_id, "code": code, "title": title}
    _ensure_open(db, group, "/api/amendments/drafts", actor, payload)
    if actor.role != PersonRole.shareholder:
        deny(db, "/api/amendments/drafts", "FORBIDDEN_ROLE", "仅股东可发起章程修订草案",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)
    if actor.id not in register_map(db, group_id):
        deny(db, "/api/amendments/drafts", "NO_AMENDMENT_REGISTER",
             f"{actor.code} 不在本组本次名册内，不能发起候选提案",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)
    if db.scalar(select(AmendmentDraft).where(AmendmentDraft.code == code)):
        deny(db, "/api/amendments/drafts", "DRAFT_CODE_TAKEN", f"草案代码 {code} 已存在",
             actor=actor, group_id=group.id, payload=payload)

    draft = AmendmentDraft(
        group_id=group.id, code=code, title=title, sponsor_id=actor.id,
        text_revision=1, current_text=text, status=AmendmentDraftStatus.draft,
        content_review=ContentReviewStatus.pending,
    )
    db.add(draft)
    db.flush()
    add_note(db, f"章程修订草案已起草：{code}",
             f"股东 {actor.code} 发起《{title}》，当前为草稿，提交后进入联署征集；"
             "联署将绑定该确切文本版本。",
             group_id=group.id, recipient_id=actor.id)
    db.commit()
    db.refresh(draft)
    return draft


def submit_draft(db: Session, actor: Person, draft_id: int) -> AmendmentDraft:
    draft = get_draft_or_404(db, draft_id)
    group = lock_group(db, draft.group_id)
    payload = {"draft_id": draft_id}
    _ensure_open(db, group, "/api/amendments/drafts/submit", actor, payload)
    if draft.sponsor_id != actor.id:
        deny(db, "/api/amendments/drafts/submit", "NOT_SPONSOR",
             "只有发起人可以提交自己的草案进入联署征集",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)
    if draft.status not in (AmendmentDraftStatus.draft, AmendmentDraftStatus.amended):
        deny(db, "/api/amendments/drafts/submit", "DRAFT_NOT_OPEN",
             f"草案当前状态为 {draft.status.value}，不能重复提交",
             actor=actor, group_id=group.id, payload=payload)
    draft.status = AmendmentDraftStatus.collecting
    draft.submitted_at = utcnow()
    db.flush()
    add_note(db, f"草案进入联署征集：{draft.code}",
             f"《{draft.title}》文本版本 r{draft.text_revision} 已开放联署；"
             "实质修改须重新确认联署，排版修复不改变含义。",
             group_id=group.id)
    db.commit()
    db.refresh(draft)
    return draft


def revise_draft(
    db: Session, actor: Person, draft_id: int, new_text: str,
    change_kind: str, diff_note: str
) -> AmendmentDraft:
    """change_kind: substantive（实质修改）| cosmetic（排版修复）。"""
    draft = get_draft_or_404(db, draft_id)
    group = lock_group(db, draft.group_id)
    payload = {"draft_id": draft_id, "change_kind": change_kind}
    _ensure_open(db, group, "/api/amendments/drafts/revise", actor, payload)
    if draft.sponsor_id != actor.id:
        deny(db, "/api/amendments/drafts/revise", "NOT_SPONSOR",
             "只有发起人可以修订自己的草案文本",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)
    if change_kind not in ("substantive", "cosmetic"):
        deny(db, "/api/amendments/drafts/revise", "BAD_CHANGE_KIND",
             "变更类型只能是 substantive（实质修改）或 cosmetic（排版修复）",
             actor=actor, group_id=group.id, payload=payload)
    if new_text.strip() == draft.current_text.strip():
        deny(db, "/api/amendments/drafts/revise", "NO_TEXT_CHANGE",
             "新文本与当前文本完全相同，无需记录修订",
             actor=actor, group_id=group.id, payload=payload)

    old_revision = draft.text_revision
    old_text = draft.current_text
    draft.text_revision = old_revision + 1
    draft.current_text = new_text
    db.add(
        AmendmentTextHistory(
            draft_id=draft.id, old_revision=old_revision, new_revision=draft.text_revision,
            change_kind=change_kind, old_text=old_text, new_text=new_text,
            diff_note=diff_note, changed_by=actor.id,
        )
    )

    bound_rows = db.scalars(
        select(Endorsement).where(
            Endorsement.group_id == group.id,
            Endorsement.status == EndorsementStatus.active,
        ).with_for_update()
    ).all()
    affected: list[Endorsement] = []
    for endorsement in bound_rows:
        bounds = json.loads(endorsement.bound_revisions)
        if draft.code not in bounds:
            continue
        affected.append(endorsement)
        if change_kind == "cosmetic":
            # 排版修复：含义不变，自动续绑新版本，联署保持有效
            bounds[draft.code] = draft.text_revision
            endorsement.bound_revisions = json.dumps(bounds, ensure_ascii=False)
        else:
            # 实质修改：该候选上的旧联署失效，整条清单置 invalidated，须股东重新确认
            endorsement.status = EndorsementStatus.invalidated
            endorsement.status_note = (
                f"草案 {draft.code} 发生实质修改（r{old_revision}→r{draft.text_revision}），"
                "绑定旧文本的联署失效，须股东重新签署确认"
            )

    if change_kind == "substantive":
        draft.status = AmendmentDraftStatus.amended
        draft.content_review = ContentReviewStatus.pending
        draft.content_review_note = "实质修改后须重新进行内容审核"
        for endorsement in affected:
            add_note(db, "你的联署须重新确认",
                     f"你联署清单中的 {draft.code}《{draft.title}》发生实质修改，"
                     "原联署已失效且不计份额；请阅读新文本后重新签署，秘书不得代填。",
                     group_id=group.id, recipient_id=endorsement.shareholder_id)
    else:
        for endorsement in affected:
            add_note(db, "草案排版修复（不改变含义）",
                     f"{draft.code} 仅做排版修复，你的联署已自动续绑 r{draft.text_revision}，"
                     "效力与偏好序次不变。",
                     group_id=group.id, recipient_id=endorsement.shareholder_id)

    add_note(db, f"草案文本修订：{draft.code}（{'实质修改' if change_kind == 'substantive' else '排版修复'}）",
             f"r{old_revision}→r{draft.text_revision}：{diff_note or '无补充说明'}。"
             + (f" {len(affected)} 条联署因实质修改失效，需发起人重新征集。"
                if change_kind == "substantive" else f" {len(affected)} 条联署自动续绑，含义不变。"),
             group_id=group.id)
    db.flush()
    db.commit()
    db.refresh(draft)
    return draft


# ---------------------------------------------------------------- 联署签署/撤回
def sign_endorsement(
    db: Session, actor: Person, group_id: int,
    preference_codes: list[str], mode: EndorsementMode
) -> Endorsement:
    group = lock_group(db, group_id)
    payload = {"group_id": group_id, "preference": preference_codes, "mode": mode.value}
    _ensure_open(db, group, "/api/amendments/endorsements", actor, payload)
    if actor.role != PersonRole.shareholder:
        deny(db, "/api/amendments/endorsements", "FORBIDDEN_ROLE",
             "仅股东本人可签署联署，秘书不能代填",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)

    registers = register_map(db, group_id)
    shares = registers.get(actor.id)
    if shares is None or shares <= 0:
        deny(db, "/api/amendments/endorsements", "NO_AMENDMENT_REGISTER",
             f"{actor.code} 在本组本次名册中无份额，不能联署",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)
    if actor.id in suspended_set(db, group_id):
        deny(db, "/api/amendments/endorsements", "ELIGIBILITY_SUSPENDED",
             f"{actor.code} 的名册资格当前处于暂停状态，联署不计份额；恢复后可重新签署",
             status.HTTP_403_FORBIDDEN, actor=actor, group_id=group.id, payload=payload)
    if active_endorsement(db, group_id, actor.id) is not None:
        deny(db, "/api/amendments/endorsements", "DUPLICATE_ENDORSEMENT",
             "你在本组已有一条有效联署，重复签名不被受理；请先撤回再重新签署",
             status.HTTP_409_CONFLICT, actor=actor, group_id=group.id, payload=payload)

    if not preference_codes:
        deny(db, "/api/amendments/endorsements", "PREF_EMPTY",
             "联署清单不能为空；只给首选时提交长度为 1 的清单",
             actor=actor, group_id=group.id, payload=payload)
    if len(set(preference_codes)) != len(preference_codes):
        deny(db, "/api/amendments/endorsements", "PREF_DUPLICATE",
             "同一备选清单内不得重复填写同一候选提案",
             actor=actor, group_id=group.id, payload=payload)

    drafts = {d.code: d for d in group_drafts(db, group_id)}
    for code in preference_codes:
        draft = drafts.get(code)
        if draft is None:
            deny(db, "/api/amendments/endorsements", "PREF_UNKNOWN_DRAFT",
                 f"候选 {code} 不属于本组", actor=actor, group_id=group.id, payload=payload)
        if draft.status != AmendmentDraftStatus.collecting:
            deny(db, "/api/amendments/endorsements", "DRAFT_NOT_COLLECTING",
                 f"{code} 当前为 {draft.status.value} 状态，未开放联署",
                 actor=actor, group_id=group.id, payload=payload)

    if mode == EndorsementMode.first_choice_lock and len(preference_codes) != 1:
        deny(db, "/api/amendments/endorsements", "BAD_LOCK_MODE",
             "立即锁定首选只能签署长度为 1 的清单",
             actor=actor, group_id=group.id, payload=payload)

    bound = {code: drafts[code].text_revision for code in preference_codes}
    endorsement = Endorsement(
        group_id=group.id, shareholder_id=actor.id,
        preference_order=json.dumps(preference_codes, ensure_ascii=False),
        bound_revisions=json.dumps(bound, ensure_ascii=False),
        shares_locked=shares, mode=mode, status=EndorsementStatus.active,
    )
    db.add(endorsement)
    db.flush()
    labels = " > ".join(preference_codes)
    add_note(db, "联署已签署（真实意愿，秘书不可代填）",
             f"你以名册全部 {shares} 份签署偏好清单：{labels}；同一份额不会拆分或重复计。",
             group_id=group.id, recipient_id=actor.id)
    first = drafts[preference_codes[0]]
    add_note(db, f"收到新联署：{first.code}",
             f"股东 {actor.code}（{shares} 份）将 {first.code} 列为首选"
             + (f"，并签署备选 {('、'.join(preference_codes[1:]))}" if len(preference_codes) > 1 else "，无备选"),
             group_id=group.id, recipient_id=first.sponsor_id)
    db.commit()
    db.refresh(endorsement)
    return endorsement


def withdraw_endorsement(db: Session, actor: Person, group_id: int) -> Endorsement:
    group = lock_group(db, group_id)
    payload = {"group_id": group_id}
    _ensure_open(db, group, "/api/amendments/endorsements/withdraw", actor, payload)
    endorsement = active_endorsement(db, group_id, actor.id)
    if endorsement is None:
        deny(db, "/api/amendments/endorsements/withdraw", "NO_ACTIVE_ENDORSEMENT",
             "你在本组没有当前有效的联署（可能已撤回或因实质修改失效）",
             status.HTTP_404_NOT_FOUND, actor=actor, group_id=group.id, payload=payload)
    endorsement.status = EndorsementStatus.withdrawn
    endorsement.status_note = "股东本人在截止前撤回联署"
    endorsement.withdrawn_at = utcnow()
    db.flush()
    add_note(db, "联署已撤回",
             f"股东 {actor.code} 撤回了本组联署，其名册份额不再计入任何候选；"
             "撤回留痕保留，可在截止前重新签署。",
             group_id=group.id, recipient_id=actor.id)
    db.commit()
    db.refresh(endorsement)
    return endorsement


# ---------------------------------------------------------------- 秘书：内容审核/资格/截止
def review_content(
    db: Session, actor: Person, draft_id: int,
    verdict: ContentReviewStatus, note: str | None
) -> AmendmentDraft:
    draft = get_draft_or_404(db, draft_id)
    group = lock_group(db, draft.group_id)
    payload = {"draft_id": draft_id, "verdict": verdict.value}
    _ensure_open(db, group, "/api/secretary/amendments/content-review", actor, payload)
    if verdict not in (ContentReviewStatus.passed, ContentReviewStatus.rejected):
        deny(db, "/api/secretary/amendments/content-review", "BAD_REVIEW_VERDICT",
             "内容审核结论只能是 passed 或 rejected；排版修复由发起人以 cosmetic 修订记录",
             actor=actor, group_id=group.id, payload=payload)
    draft.content_review = verdict
    draft.content_review_note = note
    draft.reviewed_by = actor.id
    draft.reviewed_at = utcnow()
    db.flush()
    add_note(db, f"内容审核结论：{draft.code} → {verdict.value}",
             f"秘书对 r{draft.text_revision} 文本的内容审核：{verdict.value}。{note or ''}",
             group_id=group.id)
    add_note(db, "你的草案内容审核有结论",
             f"{draft.code} 内容审核：{verdict.value}。{note or ''}",
             group_id=group.id, recipient_id=draft.sponsor_id)
    db.commit()
    db.refresh(draft)
    return draft


def set_eligibility(
    db: Session, actor: Person, group: AmendmentGroup, person: Person,
        suspend: bool, reason: str
) -> EligibilitySuspension | None:
    group_id = group.id
    payload = {"group_id": group_id, "person_code": person.code, "suspend": suspend}
    _ensure_open(db, group, "/api/secretary/amendments/eligibility", actor, payload)
    if person.id not in register_map(db, group_id):
        deny(db, "/api/secretary/amendments/eligibility", "NO_AMENDMENT_REGISTER",
             f"{person.code} 不在本组名册内", status.HTTP_404_NOT_FOUND,
             actor=actor, group_id=group.id, payload=payload)

    existing = db.scalar(
        select(EligibilitySuspension).where(
            EligibilitySuspension.group_id == group_id,
            EligibilitySuspension.person_id == person.id,
        ).with_for_update()
    )
    if suspend:
        if existing and existing.active:
            deny(db, "/api/secretary/amendments/eligibility", "ALREADY_SUSPENDED",
                 f"{person.code} 的名册资格已处于暂停状态",
                 actor=actor, group_id=group.id, payload=payload)
        if existing is None:
            existing = EligibilitySuspension(
                group_id=group_id, person_id=person.id, reason=reason,
                suspended_by=actor.id,
            )
            db.add(existing)
        else:
            existing.active = True
            existing.reason = reason
            existing.suspended_by = actor.id
            existing.suspended_at = utcnow()
            existing.restored_at = None
        # 资格暂停：有效联署标记 ineligible 留痕，恢复前不计份额（行仍保留）
        endorsement = active_endorsement(db, group_id, person.id)
        if endorsement is not None:
            endorsement.status = EndorsementStatus.ineligible
            endorsement.status_note = f"名册资格暂停：{reason}"
        db.flush()
        add_note(db, "名册资格暂停",
                 f"秘书暂停 {person.code} 在本组的名册资格：{reason}。期间其联署不计份额，"
                 "恢复后须重新签署；历史联署留痕保留。",
                 group_id=group.id)
        add_note(db, "你的名册资格被暂停",
                 f"原因：{reason}。你的联署当前不计份额，恢复资格后可重新签署。",
                 group_id=group.id, recipient_id=person.id)
    else:
        if existing is None or not existing.active:
            deny(db, "/api/secretary/amendments/eligibility", "NOT_SUSPENDED",
                 f"{person.code} 当前没有生效中的暂停记录",
                 actor=actor, group_id=group.id, payload=payload)
        existing.active = False
        existing.restored_at = utcnow()
        db.flush()
        add_note(db, "名册资格恢复",
                 f"秘书恢复 {person.code} 的名册资格；此前 ineligible 联署不自动复活，"
                 "须由股东本人重新签署确认。",
                 group_id=group.id)
        add_note(db, "你的名册资格已恢复",
                 "请重新签署联署清单；秘书不会代你恢复旧联署。",
                 group_id=group.id, recipient_id=person.id)
    db.commit()
    db.refresh(existing)
    return existing


def adjust_group_deadline(
    db: Session, actor: Person, group: AmendmentGroup, new_deadline: datetime
) -> AmendmentGroup:
    if group.status == AmendmentGroupStatus.processed:
        deny(db, "/api/secretary/amendments/deadline", "GROUP_PROCESSED",
             "联署组已完成受理办理，不能再调整截止时间",
             actor=actor, group_id=group.id, payload={"new_deadline": new_deadline.isoformat()})
    if new_deadline.tzinfo is None:
        from datetime import timezone

        new_deadline = new_deadline.replace(tzinfo=timezone.utc)
    old = group.deadline
    group.deadline = new_deadline
    db.flush()
    add_note(db, "联署截止时间调整",
             f"秘书将 {group.code} 截止时间由 {old.isoformat()} 调整为 {new_deadline.isoformat()}（演示用途）。",
             group_id=group.id)
    db.commit()
    db.refresh(group)
    return group


# ---------------------------------------------------------------- 支持度计算（双口径）
def _valid_preferences(endorsement: Endorsement, revisions: dict[str, int],
                       draft_codes: set[str]) -> list[str]:
    prefs = json.loads(endorsement.preference_order)
    bounds = json.loads(endorsement.bound_revisions)
    return [c for c in prefs if c in draft_codes and bounds.get(c) == revisions.get(c)]


def compute_support(db: Session, group: AmendmentGroup) -> dict:
    """返回双口径支持度、集中安排明细、首选保留与组内份额守恒核对。"""
    drafts = group_drafts(db, group.id)
    revisions = {d.code: d.text_revision for d in drafts}
    draft_codes = set(revisions)
    registers = register_map(db, group.id)
    suspended = suspended_set(db, group.id)
    endorsements = list(
        db.scalars(
            select(Endorsement).where(Endorsement.group_id == group.id).order_by(Endorsement.id)
        ).all()
    )

    first = {d.code: {"shares": 0, "supporters": 0} for d in drafts}
    eligible: list[tuple[Endorsement, int, list[str]]] = []
    invalidated_count = 0
    ineligible_count = 0
    active_person_ids = {
        e.shareholder_id
        for e in endorsements
        if e.status == EndorsementStatus.active
    }
    # 暂停中股东仍有（ineligible）联署行绑定的候选：名册资格闸门据此独立阻断
    suspended_bindings: dict[str, list[int]] = {d.code: [] for d in drafts}
    # 失效联署（实质修改后待重新确认）按其清单绑定到各候选；已重新签署者不再阻断
    invalidated_bindings: dict[str, list[int]] = {d.code: [] for d in drafts}
    for endorsement in endorsements:
        if endorsement.status == EndorsementStatus.invalidated:
            if endorsement.shareholder_id not in active_person_ids:
                invalidated_count += 1
            if endorsement.shareholder_id in active_person_ids:
                continue
            for code in json.loads(endorsement.preference_order):
                if code in draft_codes and endorsement.shareholder_id not in invalidated_bindings[code]:
                    invalidated_bindings[code].append(endorsement.shareholder_id)
        if endorsement.status == EndorsementStatus.ineligible:
            if endorsement.shareholder_id not in active_person_ids:
                ineligible_count += 1
            if endorsement.shareholder_id in suspended:
                prefs = json.loads(endorsement.preference_order)
                for code in prefs:
                    if code in draft_codes and endorsement.shareholder_id not in suspended_bindings[code]:
                        suspended_bindings[code].append(endorsement.shareholder_id)
        if endorsement.status != EndorsementStatus.active:
            continue
        shares = registers.get(endorsement.shareholder_id, 0)
        if shares <= 0 or endorsement.shareholder_id in suspended:
            continue
        valid_prefs = _valid_preferences(endorsement, revisions, draft_codes)
        if not valid_prefs:
            continue
        eligible.append((endorsement, shares, valid_prefs))
        first[valid_prefs[0]]["shares"] += shares
        first[valid_prefs[0]]["supporters"] += 1

    # ---- 集中安排（贪心）：在已同意偏好序次内，让尽可能多候选达到受理线 ----
    threshold = group.acceptance_threshold
    totals = {d.code: 0 for d in drafts}
    supporters = {d.code: [] for d in drafts}
    unassigned: list[dict] = []
    used_person_ids: set[int] = set()

    while True:
        available = [
            (e, s, prefs) for e, s, prefs in eligible if e.shareholder_id not in used_person_ids
        ]
        candidates = []
        for code in sorted(draft_codes):
            if totals[code] >= threshold:
                continue
            feasible = [
                (e, s, prefs) for e, s, prefs in available if code in prefs
            ]
            potential = totals[code] + sum(s for _e, s, _p in feasible)
            if potential >= threshold:
                deficit = threshold - totals[code]
                candidates.append((deficit, code, feasible))
        if not candidates:
            break
        # 缺口最小者优先；同缺口按草案代码确定次序，保证可重放
        _, chosen_code, feasible = min(candidates, key=lambda x: (x[0], x[1]))
        # 偏好序次靠前优先、同序次份额大者优先，尽量少动用次选
        feasible.sort(key=lambda item: (
            item[2].index(chosen_code), -item[1], item[0].shareholder_id
        ))
        need = threshold - totals[chosen_code]
        for e, s, prefs in feasible:
            if need <= 0:
                break
            totals[chosen_code] += s
            supporters[chosen_code].append(
                {
                    "shareholder_id": e.shareholder_id,
                    "shares": s,
                    "preference_rank": prefs.index(chosen_code) + 1,
                    "used_fallback": prefs.index(chosen_code) > 0,
                }
            )
            used_person_ids.add(e.shareholder_id)
            need -= s

    for e, s, prefs in eligible:
        if e.shareholder_id not in used_person_ids:
            unassigned.append(
                {
                    "shareholder_id": e.shareholder_id,
                    "shares": s,
                    "valid_preferences": prefs,
                    "reason": "按已同意偏好安排后，所有可达候选均已满线或无法达标，份额保留不挪用",
                }
            )

    arranged = {
        code: {"shares": totals[code], "supporters": len(supporters[code])}
        for code in draft_codes
    }
    # 首选保留：集中安排后仍落在自己首选的人数/份额
    retained_people = 0
    retained_shares = 0
    fallback_used: list[dict] = []
    for code, rows in supporters.items():
        for row in rows:
            if not row["used_fallback"]:
                retained_people += 1
                retained_shares += row["shares"]
            else:
                fallback_used.append({"draft_code": code, **row})
    total_active_people = len(eligible)
    total_active_shares = sum(s for _e, s, _p in eligible)
    conservation = {
        "register_total": sum(registers.values()),
        "active_endorsed_shares": total_active_shares,
        "arranged_shares": sum(totals.values()),
        "unassigned_shares": sum(u["shares"] for u in unassigned),
        "suspended_shares": sum(
            registers.get(pid, 0) for pid in suspended if registers.get(pid, 0)
        ),
        "守恒核对": (
            sum(totals.values()) + sum(u["shares"] for u in unassigned) == total_active_shares
        ),
    }
    return {
        "threshold": threshold,
        "first_choice": first,
        "arranged": arranged,
        "arranged_assignments": supporters,
        "unassigned": unassigned,
        "fallback_used": fallback_used,
        "suspended_bindings": suspended_bindings,
        "invalidated_bindings": invalidated_bindings,
        "first_choice_retained": {
            "people": retained_people,
            "shares": retained_shares,
            "active_people": total_active_people,
            "rate": round(retained_people / total_active_people, 4) if total_active_people else None,
        },
        "invalidated_endorsements": invalidated_count,
        "ineligible_endorsements": ineligible_count,
        "suspended_person_ids": sorted(suspended),
        "conservation": conservation,
    }


def _draft_gate_reasons(draft: AmendmentDraft, support: dict) -> tuple[dict, list[str]]:
    code = draft.code
    first = support["first_choice"][code]
    arranged = support["arranged"][code]
    threshold = support["threshold"]
    content_ready = draft.content_review == ContentReviewStatus.passed
    endorsement_ready = arranged["shares"] >= threshold
    blocked_persons = support["suspended_bindings"].get(code, [])
    register_ready = not blocked_persons
    reasons: list[str] = []
    if not content_ready:
        reasons.append(
            f"内容审核未齐：当前结论 {draft.content_review.value}"
            + (f"（{draft.content_review_note}）" if draft.content_review_note else "")
        )
    if not endorsement_ready:
        reasons.append(
            f"联署未达受理线：集中安排 {arranged['shares']} 份 < {threshold} 份，"
            f"缺口 {threshold - arranged['shares']} 份（立即锁首选口径仅 {first['shares']} 份）"
        )
    if not register_ready:
        reasons.append(
            "名册资格未齐：仍有资格暂停股东的联署绑定本候选（人员 "
            + "、".join(str(p) for p in blocked_persons) + "），恢复并重新签署前不予受理"
        )
    blocked_invalidated = support["invalidated_bindings"].get(code, [])
    if blocked_invalidated:
        reasons.append(
            "联署有效性未齐：人员 " + "、".join(str(p) for p in blocked_invalidated)
            + " 绑定本候选的联署因实质修改失效，须重新确认后才可受理"
        )
    gates = {
        "content_ready": content_ready,
        "endorsement_ready": endorsement_ready,
        "register_ready": register_ready,
    }
    return gates, reasons


def build_group_view(db: Session, group: AmendmentGroup) -> dict:
    ensure_group_processed(db, group)
    db.commit()
    support = compute_support(db, group)
    drafts_out = []
    for draft in group_drafts(db, group.id):
        gates, reasons = _draft_gate_reasons(draft, support)
        record = db.scalar(
            select(AcceptanceRecord).where(
                AcceptanceRecord.group_id == group.id,
                AcceptanceRecord.draft_id == draft.id,
            )
        )
        drafts_out.append(
            {
                "id": draft.id,
                "code": draft.code,
                "title": draft.title,
                "sponsor_id": draft.sponsor_id,
                "status": draft.status.value,
                "text_revision": draft.text_revision,
                "current_text": draft.current_text,
                "content_review": draft.content_review.value,
                "content_review_note": draft.content_review_note,
                "first_choice_shares": support["first_choice"][draft.code]["shares"],
                "first_choice_supporters": support["first_choice"][draft.code]["supporters"],
                "arranged_shares": support["arranged"][draft.code]["shares"],
                "arranged_supporters": support["arranged"][draft.code]["supporters"],
                "arranged_assignments": support["arranged_assignments"][draft.code],
                "threshold": support["threshold"],
                **gates,
                "missing_reasons": reasons,
                "acceptance": record.decision.value if record else None,
            }
        )

    first_accepted = sum(
        1 for d in drafts_out if d["first_choice_shares"] >= support["threshold"]
    )
    arranged_accepted = sum(
        1 for d in drafts_out if d["arranged_shares"] >= support["threshold"]
    )
    register_rows = []
    persons = {p.id: p for p in db.scalars(select(Person)).all()}
    for person_id, shares in register_map(db, group.id).items():
        person = persons.get(person_id)
        register_rows.append(
            {
                "person_id": person_id,
                "code": person.code if person else str(person_id),
                "name": person.name if person else "",
                "shares": shares,
                "suspended": person_id in support["suspended_person_ids"],
            }
        )
    return {
        "group": group,
        "drafts": drafts_out,
        "support": support,
        "register": register_rows,
        "summary": {
            "draft_count": len(drafts_out),
            "first_choice_accepted_count": first_accepted,
            "arranged_accepted_count": arranged_accepted,
            "first_choice_retained": support["first_choice_retained"],
            "conservation": support["conservation"],
        },
        "strategy_note": (
            "受理办理采用截止集中安排：仅使用股东已签署清单内的偏好序次，贪心使更多候选达到 "
            f"{support['threshold']} 份受理线；同时并列展示立即锁定首选口径。"
            "两种口径使用相同意愿，不临时造备选，不宣称所有目标同时最优。受理不等于表决通过。"
        ),
    }


# ---------------------------------------------------------------- 截止受理办理
def process_group(db: Session, group: AmendmentGroup) -> list[AcceptanceRecord]:
    support = compute_support(db, group)
    drafts = group_drafts(db, group.id)
    records: list[AcceptanceRecord] = []
    for draft in drafts:
        gates, reasons = _draft_gate_reasons(draft, support)
        all_ready = all(gates.values())
        record = AcceptanceRecord(
            group_id=group.id,
            draft_id=draft.id,
            first_choice_shares=support["first_choice"][draft.code]["shares"],
            first_choice_supporters=support["first_choice"][draft.code]["supporters"],
            arranged_shares=support["arranged"][draft.code]["shares"],
            arranged_supporters=support["arranged"][draft.code]["supporters"],
            arranged_assignments_json=json.dumps(
                support["arranged_assignments"][draft.code], ensure_ascii=False
            ),
            content_ready=gates["content_ready"],
            endorsement_ready=gates["endorsement_ready"],
            register_ready=gates["register_ready"],
            missing_reasons=json.dumps(reasons, ensure_ascii=False),
            decision=(
                AcceptanceDecision.accepted if all_ready
                else AcceptanceDecision.not_accepted
            ),
        )
        db.add(record)
        records.append(record)
        draft.status = AmendmentDraftStatus.closed
        draft.closed_at = utcnow()

    group.status = AmendmentGroupStatus.processed
    group.processed_at = utcnow()
    db.flush()
    accepted_codes = [
        d.code for d, r in zip(drafts, records) if r.decision == AcceptanceDecision.accepted
    ]
    add_note(db, f"受理办理完成：{group.code}",
             f"共 {len(drafts)} 份候选，进入正式议程 {len(accepted_codes)} 份："
             f"{('、'.join(accepted_codes) or '无')}。受理不等于表决通过；"
             "未受理事项需发起人按缺失原因重新征集。此后仅受理复核案件，原记录不挪动。",
             group_id=group.id)
    db.flush()
    return records


# ---------------------------------------------------------------- 截止后复核
def create_amendment_review(
    db: Session, actor: Person, group_id: int,
    draft_id: int | None, title: str, detail: str
) -> AmendmentReviewCase:
    group = get_group_or_404(db, group_id)
    ensure_group_processed(db, group)
    db.commit()
    if group.status != AmendmentGroupStatus.processed:
        deny(db, "/api/amendments/reviews", "AMENDMENT_REVIEW_ONLY_AFTER_PROCESSED",
             "复核案件只能在截止受理办理后提出，截止前请直接撤回/重新签署",
             actor=actor, group_id=group.id, payload={"title": title})
    if draft_id is not None and db.get(AmendmentDraft, draft_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "草案不存在")
    case = AmendmentReviewCase(
        group_id=group.id, draft_id=draft_id, requester_id=actor.id,
        title=title, detail=detail,
    )
    db.add(case)
    db.flush()
    add_note(db, "章程修订复核案件已登记",
             f"{actor.code} 就 {group.code} 提出复核：{title}。复核不回写原受理记录。",
             group_id=group.id)
    db.commit()
    db.refresh(case)
    return case


def resolve_amendment_review(
    db: Session, actor: Person, case: AmendmentReviewCase, resolution: str
) -> AmendmentReviewCase:
    case.status = ReviewStatus.resolved
    case.resolution = resolution
    case.resolved_at = utcnow()
    db.flush()
    add_note(db, "章程修订复核案件已答复",
             f"案件《{case.title}》已答复：{resolution}。原受理记录保持不变。",
             group_id=case.group_id, recipient_id=case.requester_id)
    db.commit()
    db.refresh(case)
    return case
