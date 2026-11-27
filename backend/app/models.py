"""股东会议案表决应用的持久化模型（全部为虚构演示数据）。"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PersonRole(str, enum.Enum):
    shareholder = "shareholder"
    proxy = "proxy"
    secretary = "secretary"
    auditor = "auditor"


class ProposalStatus(str, enum.Enum):
    open = "open"          # 投票进行中
    sealed = "sealed"      # 截止封存，不可回写


class DelegationStatus(str, enum.Enum):
    pending = "pending"      # 已起草，待股东确认
    confirmed = "confirmed"  # 股东确认，当前有效
    revoked = "revoked"      # 股东已撤回


class CredentialStatus(str, enum.Enum):
    issued = "issued"
    voided = "voided"


class BallotChoice(str, enum.Enum):
    FOR = "for"
    AGAINST = "against"
    ABSTAIN = "abstain"


class VoteMode(str, enum.Enum):
    credential = "credential"  # 预签份额投票凭据
    online = "online"          # 在线核验当前有效委托关系


class VoteStatus(str, enum.Enum):
    active = "active"                # 当前有效
    withdrawn = "withdrawn"          # 因委托撤回而退出有效集合
    late_rejected = "late_rejected"  # 截止后晚到，未进入有效集合


class ReviewStatus(str, enum.Enum):
    open = "open"
    resolved = "resolved"


# ---------------------------------------------------------------- 章程修订联署
class AmendmentGroupStatus(str, enum.Enum):
    collecting = "collecting"  # 联署征集中
    processed = "processed"    # 截止后已完成受理办理


class AmendmentDraftStatus(str, enum.Enum):
    draft = "draft"            # 草稿，尚未提交联署征集
    collecting = "collecting"  # 联署征集中
    amended = "amended"        # 实质修改后旧联署失效，需重新征集
    closed = "closed"          # 截止关闭，等待/已完成受理办理


class ContentReviewStatus(str, enum.Enum):
    pending = "pending"      # 待秘书内容审核
    passed = "passed"        # 内容审核通过（文本合格）
    cosmetic = "cosmetic"    # 仅排版修复，含义不变，旧联署继续有效
    rejected = "rejected"    # 实质/形式不合格


class EligibilityStatus(str, enum.Enum):
    active = "active"        # 名册资格正常
    suspended = "suspended"  # 名册资格被暂停（虚构），联署不计份额


class EndorsementStatus(str, enum.Enum):
    active = "active"        # 当前有效联署（按偏好序）
    withdrawn = "withdrawn"  # 股东撤回
    invalidated = "invalidated"  # 提案实质修改后旧联署失效，需重新确认
    ineligible = "ineligible"    # 名册资格暂停期间不计份额（记录保留）
    duplicate = "duplicate"      # 重复签名被拒收留痕（不落正式联署，仅事件表使用）


class EndorsementMode(str, enum.Enum):
    preference_list = "preference_list"  # 有序备选清单（至少含首选）
    first_choice_lock = "first_choice_lock"  # 立即锁定首选


class AcceptanceDecision(str, enum.Enum):
    accepted = "accepted"      # 达到受理线且三项齐备，进入正式议程
    not_accepted = "not_accepted"  # 未达线或要件不齐，退回发起人重新征集


class Person(Base):
    __tablename__ = "persons"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64))
    role: Mapped[PersonRole] = mapped_column(Enum(PersonRole, name="person_role"))
    # 演示登录口令（明文仅用于虚构模拟，不代表真实认证方案）
    demo_password: Mapped[str] = mapped_column(String(64), default="demo123")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RegisterEntry(Base):
    """登记日固定的有权份额；登记日后交易不改变本次额度。"""

    __tablename__ = "register_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), unique=True)
    share_class: Mapped[str] = mapped_column(String(16), default="ordinary")
    shares: Mapped[int] = mapped_column(Integer, CheckConstraint("shares >= 0"))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    person: Mapped[Person] = relationship()


class Proposal(Base):
    __tablename__ = "proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text, default="")
    # 有权类别（虚构章程：只允许 ordinary 类别，另以 R2 演示限制）
    eligible_classes: Mapped[str] = mapped_column(String(128), default="ordinary")
    # 虚构通过标准：赞成严格超过参与有权票的一半
    pass_rule: Mapped[str] = mapped_column(String(128), default="for_gt_half_of_participating")
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(ProposalStatus, name="proposal_status"), default=ProposalStatus.open
    )
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecusalEntry(Base):
    """议案回避名单（按份额回避），带版本号；秘书可在截止前调整。"""

    __tablename__ = "recusal_entries"
    __table_args__ = (UniqueConstraint("proposal_id", "person_id", name="uq_recusal_proposal_person"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    shares: Mapped[int] = mapped_column(Integer, CheckConstraint("shares >= 0"))
    reason: Mapped[str] = mapped_column(String(255), default="关联交易回避（虚构）")
    version: Mapped[int] = mapped_column(Integer, default=1)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    person: Mapped[Person] = relationship()


class RecusalChangeLog(Base):
    __tablename__ = "recusal_change_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    old_version: Mapped[int] = mapped_column(Integer)
    new_version: Mapped[int] = mapped_column(Integer)
    change_json: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Attendance(Base):
    """秘书核准的出席范围；未出席份额不伪作弃权，也不进分母。"""

    __tablename__ = "attendances"
    __table_args__ = (UniqueConstraint("proposal_id", "person_id", name="uq_attendance_proposal_person"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    approved_by: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Delegation(Base):
    """按议案、按份额的部分委托；不可转委托，不可跨议案拼接。"""

    __tablename__ = "delegations"
    __table_args__ = (
        UniqueConstraint("proposal_id", "shareholder_id", "proxy_id", name="uq_delegation_triple"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    shareholder_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True)
    proxy_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True)
    shares: Mapped[int] = mapped_column(Integer, CheckConstraint("shares > 0"))
    status: Mapped[DelegationStatus] = mapped_column(
        Enum(DelegationStatus, name="delegation_status"), default=DelegationStatus.pending
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    shareholder: Mapped[Person] = relationship(foreign_keys=[shareholder_id])
    proxy: Mapped[Person] = relationship(foreign_keys=[proxy_id])


class VoteCredential(Base):
    """预签份额投票凭据：按议案把可用份额拆成持票人可控的令牌。"""

    __tablename__ = "vote_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    shareholder_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True)
    holder_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), comment="持票人：股东本人或代理人")
    shares: Mapped[int] = mapped_column(Integer, CheckConstraint("shares > 0"))
    status: Mapped[CredentialStatus] = mapped_column(
        Enum(CredentialStatus, name="credential_status"), default=CredentialStatus.issued
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Ballot(Base):
    """一次投票提交；凭据票与在线票统一落表，旧票保留并标记退出原因。"""

    __tablename__ = "ballots"

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    shareholder_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True, comment="份额归属股东")
    voter_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True, comment="实际投票人")
    credential_id: Mapped[int | None] = mapped_column(
        ForeignKey("vote_credentials.id"), unique=True, nullable=True
    )
    delegation_id: Mapped[int | None] = mapped_column(ForeignKey("delegations.id"), nullable=True)
    mode: Mapped[VoteMode] = mapped_column(Enum(VoteMode, name="vote_mode"))
    choice: Mapped[BallotChoice] = mapped_column(Enum(BallotChoice, name="ballot_choice"))
    shares: Mapped[int] = mapped_column(Integer, CheckConstraint("shares > 0"))
    status: Mapped[VoteStatus] = mapped_column(
        Enum(VoteStatus, name="vote_status"), default=VoteStatus.active, index=True
    )
    rejected_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VoteLedger(Base):
    """每股（归属股东维度）在每议案的当前有效占用，唯一约束兜底防双花。"""

    __tablename__ = "vote_ledger"
    __table_args__ = (
        UniqueConstraint("proposal_id", "voter_id", "shareholder_id", name="uq_ledger_triple"),
        CheckConstraint("used_shares >= 0", name="ck_ledger_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    voter_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), comment="占用方：本人或代理人")
    shareholder_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), comment="份额归属股东")
    used_shares: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class TallyVersion(Base):
    """计票版本：每次有效集合变化或封存都留一版快照。"""

    __tablename__ = "tally_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    trigger: Mapped[str] = mapped_column(String(64))
    snapshot_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("proposal_id", "version", name="uq_tally_proposal_version"),)


class ReviewCase(Base):
    """截止后的复核案件：只能记录与答复，不能回写封存结果。"""

    __tablename__ = "review_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id"), index=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, name="review_status"), default=ReviewStatus.open
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HandlingNote(Base):
    """每方可见的办理说明；recipient 为空表示全场可见。"""

    __tablename__ = "handling_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int | None] = mapped_column(ForeignKey("proposals.id"), nullable=True, index=True)
    amendment_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("amendment_groups.id"), nullable=True, index=True
    )
    recipient_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DenialEvent(Base):
    """每次被拒都留痕：接口、载荷、原因代码与明细。"""

    __tablename__ = "denial_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int | None] = mapped_column(ForeignKey("proposals.id"), nullable=True, index=True)
    amendment_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("amendment_groups.id"), nullable=True, index=True
    )
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    endpoint: Mapped[str] = mapped_column(String(128))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    reason_code: Mapped[str] = mapped_column(String(64), index=True)
    reason_detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ================================================================ 章程修订联署
class AmendmentGroup(Base):
    """同一条款的互斥章程修订构成一个组；组内每名股东的全部名册份额只能支持一份。"""

    __tablename__ = "amendment_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    clause_ref: Mapped[str] = mapped_column(String(64), comment="修订针对的章程条款（虚构）")
    # 虚构受理门槛：每份候选提案至少 200 份额才可受理
    acceptance_threshold: Mapped[int] = mapped_column(Integer, default=200)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[AmendmentGroupStatus] = mapped_column(
        Enum(AmendmentGroupStatus, name="amendment_group_status"),
        default=AmendmentGroupStatus.collecting,
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AmendmentDraft(Base):
    """互斥候选提案草稿；联署绑定确切文本，实质修改须重新确认。"""

    __tablename__ = "amendment_drafts"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("amendment_groups.id"), index=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    sponsor_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), comment="发起人")
    text_revision: Mapped[int] = mapped_column(Integer, default=1, comment="文本版本号")
    current_text: Mapped[str] = mapped_column(Text, comment="当前确切修订文本（联署绑定对象）")
    status: Mapped[AmendmentDraftStatus] = mapped_column(
        Enum(AmendmentDraftStatus, name="amendment_draft_status"),
        default=AmendmentDraftStatus.draft,
    )
    # 三项要件之一：内容审核状态
    content_review: Mapped[ContentReviewStatus] = mapped_column(
        Enum(ContentReviewStatus, name="content_review_status"),
        default=ContentReviewStatus.pending,
    )
    content_review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sponsor: Mapped[Person] = relationship(foreign_keys=[sponsor_id])
    group: Mapped[AmendmentGroup] = relationship()


class AmendmentTextHistory(Base):
    """文本变更留痕：区分实质修改（旧联署失效）与排版修复（含义不变）。"""

    __tablename__ = "amendment_text_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("amendment_drafts.id"), index=True)
    old_revision: Mapped[int] = mapped_column(Integer)
    new_revision: Mapped[int] = mapped_column(Integer)
    change_kind: Mapped[str] = mapped_column(String(16), comment="substantive | cosmetic")
    old_text: Mapped[str] = mapped_column(Text)
    new_text: Mapped[str] = mapped_column(Text)
    diff_note: Mapped[str] = mapped_column(Text, default="")
    changed_by: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EligibilitySuspension(Base):
    """名册资格暂停记录（虚构）：暂停期间该股东联署不计份额，恢复后自动重新计。"""

    __tablename__ = "eligibility_suspensions"
    __table_args__ = (
        UniqueConstraint("group_id", "person_id", name="uq_suspension_group_person"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("amendment_groups.id"), index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True)
    reason: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    suspended_by: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    suspended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    person: Mapped[Person] = relationship(foreign_keys=[person_id])


class Endorsement(Base):
    """股东真实联署：一个组内每人至多一条有效清单，份额按名册全份、不拆分、不跨提案重复。

    历史行（withdrawn/invalidated/ineligible）全部保留用于回放；同一组仅一条 active
    由服务层在组行锁内保证。
    """

    __tablename__ = "endorsements"
    __table_args__ = (
        Index("ix_endorsement_group_shareholder", "group_id", "shareholder_id"),
        CheckConstraint("preference_order::text <> ''", name="ck_endorsement_pref_nonempty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("amendment_groups.id"), index=True)
    shareholder_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True)
    # 有序备选清单，例如 ["Q","P"]：第 1 位即首选；只给首选时清单长度为 1
    preference_order: Mapped[str] = mapped_column(Text, comment="JSON 数组，draft_code 的有序偏好")
    # 联署时绑定的各草案文本版本，实质修改后对应位失效、需重新确认
    bound_revisions: Mapped[str] = mapped_column(Text, comment="JSON：draft_code -> 绑定 revision")
    shares_locked: Mapped[int] = mapped_column(Integer, comment="签署时名册全份（不拆分）")
    mode: Mapped[EndorsementMode] = mapped_column(
        Enum(EndorsementMode, name="endorsement_mode"), default=EndorsementMode.preference_list
    )
    status: Mapped[EndorsementStatus] = mapped_column(
        Enum(EndorsementStatus, name="endorsement_status"),
        default=EndorsementStatus.active, index=True,
    )
    status_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    shareholder: Mapped[Person] = relationship()


class AcceptanceRecord(Base):
    """截止受理办理结果：两种口径并列，受理记录保留，截止后不静默挪动已使用联署。"""

    __tablename__ = "acceptance_records"
    __table_args__ = (
        UniqueConstraint("group_id", "draft_id", name="uq_acceptance_group_draft"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("amendment_groups.id"), index=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("amendment_drafts.id"), index=True)
    # 立即锁定首选口径
    first_choice_shares: Mapped[int] = mapped_column(Integer, default=0)
    first_choice_supporters: Mapped[int] = mapped_column(Integer, default=0)
    # 截止集中安排口径（使用股东已同意的备选序次）
    arranged_shares: Mapped[int] = mapped_column(Integer, default=0)
    arranged_supporters: Mapped[int] = mapped_column(Integer, default=0)
    arranged_assignments_json: Mapped[str] = mapped_column(Text, default="{}")
    # 三项要件
    content_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    endorsement_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    register_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    missing_reasons: Mapped[str] = mapped_column(Text, default="[]", comment="JSON 未达标/不齐原因")
    decision: Mapped[AcceptanceDecision] = mapped_column(
        Enum(AcceptanceDecision, name="acceptance_decision"),
        default=AcceptanceDecision.not_accepted,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AmendmentRegisterEntry(Base):
    """联署组本次名册快照：与议案表决名册相互独立的另一次登记日（虚构）。"""

    __tablename__ = "amendment_register_entries"
    __table_args__ = (
        UniqueConstraint("group_id", "person_id", name="uq_amendment_register_pair"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("amendment_groups.id"), index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id"), index=True)
    shares: Mapped[int] = mapped_column(Integer, CheckConstraint("shares >= 0"))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    person: Mapped[Person] = relationship()


class AmendmentReviewCase(Base):
    """截止后的复核案件：只登记与答复，不回写原受理记录。"""

    __tablename__ = "amendment_review_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("amendment_groups.id"), index=True)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("amendment_drafts.id"), nullable=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, name="amendment_review_status"), default=ReviewStatus.open
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
