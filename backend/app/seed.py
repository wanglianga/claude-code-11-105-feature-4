"""虚构演示数据：身份、登记名册、议案、初始回避名单与出席核准。

所有主体、公司与规则均为本题虚构，不用于推断真实公司法律结论。
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import (
    AmendmentDraft,
    AmendmentDraftStatus,
    AmendmentGroup,
    AmendmentGroupStatus,
    AmendmentRegisterEntry,
    Attendance,
    Person,
    PersonRole,
    Proposal,
    RecusalEntry,
    RegisterEntry,
    utcnow,
)

DEMO_PASSWORD = "demo123"


def _person(db: Session, code: str, name: str, role: PersonRole) -> Person:
    existing = db.scalar(select(Person).where(Person.code == code))
    if existing:
        return existing
    p = Person(code=code, name=name, role=role, demo_password=DEMO_PASSWORD)
    db.add(p)
    db.flush()
    return p


def seed_demo_data(db: Session) -> None:
    settings = get_settings()
    now = utcnow()

    # ---------- 虚构身份 ----------
    sec = _person(db, "SEC", "秘书·闻岚", PersonRole.secretary)
    aud = _person(db, "AUD", "复核·纪明", PersonRole.auditor)

    a = _person(db, "A", "股东·甲安", PersonRole.shareholder)
    b = _person(db, "B", "股东·乙方", PersonRole.shareholder)
    c = _person(db, "C", "股东·丙辰", PersonRole.shareholder)
    d = _person(db, "D", "股东·丁达", PersonRole.shareholder)
    e = _person(db, "E", "股东·戊和", PersonRole.shareholder)

    p = _person(db, "P", "代理·彭璞", PersonRole.proxy)
    q = _person(db, "Q", "代理·邱琴", PersonRole.proxy)

    # ---------- 登记日固定名册（之后交易不改本次额度） ----------
    registers = [
        (a, "ordinary", 100),
        (b, "ordinary", 40),
        (c, "ordinary", 80),
        (d, "preferred", 50),
        (e, "ordinary", 30),
    ]
    for person, share_class, shares in registers:
        exists = db.scalar(
            select(RegisterEntry).where(RegisterEntry.person_id == person.id)
        )
        if not exists:
            db.add(RegisterEntry(person_id=person.id, share_class=share_class, shares=shares))

    # ---------- 议案 ----------
    def _proposal(code: str, title: str, detail: str, classes: str, deadline_seconds: int | None,
                  days: int) -> Proposal:
        existing = db.scalar(select(Proposal).where(Proposal.code == code))
        if existing:
            return existing
        deadline = now + timedelta(seconds=deadline_seconds) if deadline_seconds else now + timedelta(days=days)
        prop = Proposal(
            code=code,
            title=title,
            detail=detail,
            eligible_classes=classes,
            pass_rule="for_gt_half_of_participating",
            deadline=deadline,
        )
        db.add(prop)
        db.flush()
        return prop

    r1 = _proposal(
        "R1", "议案R1：年度利润分配（虚构）",
        "普通决议：赞成严格超过参与有权票一半即通过；弃权计入参与分母。",
        "ordinary", None, settings.seed_proposal_days,
    )
    r2 = _proposal(
        "R2", "议案R2：关联交易框架（虚构）",
        "关联交易决议：丙辰存在关联关系，按章程回避对应份额，回避份额不计分母。",
        "ordinary", None, settings.seed_proposal_days,
    )
    r3 = _proposal(
        "R3", "议案R3：短时限紧急议案（虚构）",
        f"截止时间较短（{settings.seed_short_deadline_seconds} 秒），用于演示截止瞬间旧票晚到被拒收。",
        "ordinary", settings.seed_short_deadline_seconds, 0,
    )
    r4 = _proposal(
        "R4", "议案R4：优先类别股东事项（虚构）",
        "仅 preferred 类别有权；ordinary 股东无投票权，提交时按类别拒收。",
        "preferred", None, settings.seed_proposal_days,
    )

    # ---------- 初始回避名单（R2：C 回避 30 份） ----------
    if not db.scalar(select(RecusalEntry).where(RecusalEntry.proposal_id == r2.id)):
        db.add(
            RecusalEntry(proposal_id=r2.id, person_id=c.id, shares=30,
                         reason="关联交易对方，按虚构章程回避", version=1)
        )

    # ---------- 秘书核准出席范围 ----------
    attendance_plan = {
        r1.id: [a, b, c, e],   # D 为 preferred，R1 无权
        r2.id: [a, b, c, e],
        r3.id: [a, b],
        r4.id: [d],            # 仅 D 有权且出席
    }
    for proposal_id, persons in attendance_plan.items():
        for person in persons:
            exists = db.scalar(
                select(Attendance).where(
                    Attendance.proposal_id == proposal_id,
                    Attendance.person_id == person.id,
                )
            )
            if not exists:
                db.add(
                    Attendance(proposal_id=proposal_id, person_id=person.id, approved_by=sec.id)
                )

    _seed_amendment_group(db, sec, now, settings, a, b, c, d)

    db.commit()


def _seed_amendment_group(db: Session, sec: Person, now, settings,
                          a: Person, b: Person, c: Person, d: Person) -> None:
    """章程第12条互斥修订联署组（虚构）：A/B/C/D 本次名册各 100 份，候选 P/Q/R。"""
    from .models import ContentReviewStatus

    group = db.scalar(select(AmendmentGroup).where(AmendmentGroup.code == "G1"))
    if group is None:
        group = AmendmentGroup(
            code="G1",
            title="章程第12条互斥修订联署组（虚构）",
            clause_ref="章程第12条·董事会提名门槛",
            acceptance_threshold=200,
            deadline=now + timedelta(days=settings.seed_proposal_days),
            status=AmendmentGroupStatus.collecting,
        )
        db.add(group)
        db.flush()

    # 本组独立名册：与议案表决名册是两次不同的登记日（虚构）
    for person in (a, b, c, d):
        exists = db.scalar(
            select(AmendmentRegisterEntry).where(
                AmendmentRegisterEntry.group_id == group.id,
                AmendmentRegisterEntry.person_id == person.id,
            )
        )
        if not exists:
            db.add(
                AmendmentRegisterEntry(group_id=group.id, person_id=person.id, shares=100)
            )

    def _draft(code: str, title: str, text: str, sponsor: Person) -> None:
        if db.scalar(select(AmendmentDraft).where(AmendmentDraft.code == code)):
            return
        db.add(
            AmendmentDraft(
                group_id=group.id, code=code, title=title, sponsor_id=sponsor.id,
                text_revision=1, current_text=text,
                status=AmendmentDraftStatus.collecting,
                content_review=ContentReviewStatus.pending,
                submitted_at=now,
            )
        )

    _draft(
        "P", "候选P：提名门槛降至持股 3%（虚构）",
        "第12条第1款修订为：单独或合计持有公司 3% 以上股份的股东可提名董事候选人。",
        a,
    )
    _draft(
        "Q", "候选Q：提名门槛维持 5% 并增设联名机制（虚构）",
        "第12条第1款修订为：维持 5% 提名门槛；两名以上股东可联名提名，联名份额合并计算。",
        b,
    )
    _draft(
        "R", "候选R：提名门槛提高至 8%（虚构）",
        "第12条第1款修订为：单独或合计持有公司 8% 以上股份的股东方可提名董事候选人。",
        d,
    )
    db.flush()
