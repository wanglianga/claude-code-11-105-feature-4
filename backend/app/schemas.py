"""API 请求/响应模式。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from .models import BallotChoice, CredentialStatus, DelegationStatus, ProposalStatus, VoteMode, VoteStatus


# ---------- 认证 ----------
class LoginIn(BaseModel):
    code: str
    password: str


class PersonOut(BaseModel):
    id: int
    code: str
    name: str
    role: str

    model_config = {"from_attributes": True}


class LoginOut(BaseModel):
    token: str
    person: PersonOut


# ---------- 名册 / 议案 ----------
class RegisterOut(BaseModel):
    person: PersonOut
    share_class: str
    shares: int

    model_config = {"from_attributes": True}


class RecusalOut(BaseModel):
    id: int
    person_id: int
    person_code: str
    person_name: str
    shares: int
    reason: str
    version: int
    effective_at: datetime


class ProposalOut(BaseModel):
    id: int
    code: str
    title: str
    detail: str
    eligible_classes: str
    pass_rule: str
    deadline: datetime
    status: ProposalStatus
    sealed_at: datetime | None = None


# ---------- 委托 ----------
class DelegationCreateIn(BaseModel):
    proposal_id: int
    proxy_code: str = Field(min_length=1)
    shares: int = Field(gt=0)


class DelegationConfirmIn(BaseModel):
    delegation_id: int


class DelegationOut(BaseModel):
    id: int
    proposal_id: int
    shareholder: PersonOut
    proxy: PersonOut
    shares: int
    status: DelegationStatus
    confirmed_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- 凭据 ----------
class CredentialIssueIn(BaseModel):
    proposal_id: int
    # 每份凭据的持票人与份额；本人凭据 holder_code 填本人 code
    holder_code: str
    shares: int = Field(gt=0)


class CredentialOut(BaseModel):
    id: int
    token: str
    proposal_id: int
    shareholder_id: int
    holder_id: int
    holder_name: str
    shares: int
    status: CredentialStatus
    voided_at: datetime | None
    void_reason: str | None
    created_at: datetime


class CredentialVoidIn(BaseModel):
    credential_id: int
    reason: str = "委托撤回/份额调整，凭据作废重发"


# ---------- 投票 ----------
class CredentialVoteIn(BaseModel):
    token: str
    choice: BallotChoice


class OnlineVoteIn(BaseModel):
    proposal_id: int
    shareholder_code: str = Field(description="份额归属股东；本人投票填本人 code，代理填委托人 code")
    choice: BallotChoice
    shares: int = Field(gt=0)


class BallotOut(BaseModel):
    id: int
    proposal_id: int
    shareholder_id: int
    voter_id: int
    credential_id: int | None
    delegation_id: int | None
    mode: VoteMode
    choice: BallotChoice
    shares: int
    status: VoteStatus
    rejected_reason: str | None
    submitted_at: datetime
    resolved_at: datetime | None

    model_config = {"from_attributes": True}


# ---------- 计票 / 复核 ----------
class TallySnapshot(BaseModel):
    proposal_id: int
    version: int
    trigger: str
    status: ProposalStatus
    eligible_total: int = Field(description="有权总份额（登记名册，按类别）")
    recused_shares: int = Field(description="回避份额（不计分母）")
    absent_shares: int = Field(description="未出席份额（不伪作弃权，不计分母）")
    attending_base: int = Field(description="出席分母 = 有权-回避-未出席")
    active_shares: int = Field(description="当前有效票份额合计")
    for_shares: int
    against_shares: int
    abstain_shares: int
    participating_shares: int = Field(description="参与有权票：有效票（含弃权）合计")
    passed: bool | None
    rule: str
    generated_at: datetime


class TallyVersionOut(BaseModel):
    id: int
    version: int
    trigger: str
    snapshot: TallySnapshot
    created_at: datetime


class SealIn(BaseModel):
    proposal_id: int


class DeadlineAdjustIn(BaseModel):
    proposal_id: int
    new_deadline: datetime = Field(description="ISO8601，带时区")


class ReviewCreateIn(BaseModel):
    proposal_id: int
    title: str = Field(min_length=1, max_length=200)
    detail: str


class ReviewResolveIn(BaseModel):
    case_id: int
    resolution: str = Field(min_length=1)


class ReviewOut(BaseModel):
    id: int
    proposal_id: int
    requester_id: int
    title: str
    detail: str
    status: str
    resolution: str | None
    created_at: datetime
    resolved_at: datetime | None

    model_config = {"from_attributes": True}


# ---------- 回避调整 / 出席 ----------
class RecusalUpsertIn(BaseModel):
    proposal_id: int
    person_code: str
    shares: int = Field(ge=0)
    reason: str | None = None


class RecusalRemoveIn(BaseModel):
    proposal_id: int
    person_code: str


class AttendanceApproveIn(BaseModel):
    proposal_id: int
    person_codes: list[str]


# ---------- 办理说明 / 拒绝事件 ----------
class NoteOut(BaseModel):
    id: int
    proposal_id: int | None
    amendment_group_id: int | None
    recipient_id: int | None
    title: str
    body: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DenialOut(BaseModel):
    id: int
    proposal_id: int | None
    actor_id: int | None
    endpoint: str
    payload_json: str
    reason_code: str
    reason_detail: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AvailableShareOut(BaseModel):
    """某股东在某议案下的份额视图。"""

    proposal_id: int
    shareholder_id: int
    register_shares: int
    recused_shares: int
    attending: bool
    delegated_confirmed: int
    self_available: int
    proxy_available_breakdown: list[dict]
    self_used: int
    proxy_used_breakdown: list[dict]


# ============================================================ 章程修订联署
class DraftCreateIn(BaseModel):
    group_id: int
    code: str = Field(min_length=1, max_length=16)
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1)


class DraftIdIn(BaseModel):
    draft_id: int


class DraftReviseIn(BaseModel):
    draft_id: int
    new_text: str = Field(min_length=1)
    change_kind: str = Field(description="substantive（实质修改）| cosmetic（排版修复）")
    diff_note: str = ""


class EndorsementSignIn(BaseModel):
    group_id: int
    preference: list[str] = Field(description="有序备选清单，第 1 位为首选；只给首选时长度为 1")
    mode: str = Field(default="preference_list",
                      description="preference_list | first_choice_lock")


class EndorsementWithdrawIn(BaseModel):
    group_id: int


class EndorsementOut(BaseModel):
    id: int
    group_id: int
    shareholder: PersonOut
    preference: list[str]
    bound_revisions: dict
    shares_locked: int
    mode: str
    status: str
    status_note: str | None
    signed_at: datetime
    withdrawn_at: datetime | None


class ContentReviewIn(BaseModel):
    draft_id: int
    verdict: str = Field(description="passed | rejected")
    note: str | None = None


class EligibilityIn(BaseModel):
    group_id: int
    person_code: str
    suspend: bool
    reason: str = "名册资格暂停（虚构）"


class GroupDeadlineIn(BaseModel):
    group_id: int
    new_deadline: datetime = Field(description="ISO8601，带时区")


class AmendmentReviewCreateIn(BaseModel):
    group_id: int
    draft_id: int | None = None
    title: str = Field(min_length=1, max_length=200)
    detail: str


class AmendmentReviewResolveIn(BaseModel):
    case_id: int
    resolution: str = Field(min_length=1)


class AmendmentReviewOut(BaseModel):
    id: int
    group_id: int
    draft_id: int | None
    requester_id: int
    title: str
    detail: str
    status: str
    resolution: str | None
    created_at: datetime
    resolved_at: datetime | None

    model_config = {"from_attributes": True}


class TextHistoryOut(BaseModel):
    id: int
    draft_id: int
    old_revision: int
    new_revision: int
    change_kind: str
    old_text: str
    new_text: str
    diff_note: str
    changed_by: int
    created_at: datetime

    model_config = {"from_attributes": True}


class AcceptanceRecordOut(BaseModel):
    id: int
    group_id: int
    draft_id: int
    first_choice_shares: int
    first_choice_supporters: int
    arranged_shares: int
    arranged_supporters: int
    arranged_assignments: list[dict]
    content_ready: bool
    endorsement_ready: bool
    register_ready: bool
    missing_reasons: list[str]
    decision: str
