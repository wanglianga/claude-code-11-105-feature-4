export type Role = "shareholder" | "proxy" | "secretary" | "auditor";

export interface Person {
  id: number;
  code: string;
  name: string;
  role: Role;
}

export interface RegisterEntry {
  person: Person;
  share_class: string;
  shares: number;
}

export interface Proposal {
  id: number;
  code: string;
  title: string;
  detail: string;
  eligible_classes: string;
  pass_rule: string;
  deadline: string;
  status: "open" | "sealed";
  sealed_at?: string | null;
}

export interface Recusal {
  id: number;
  person_id: number;
  person_code: string;
  person_name: string;
  shares: number;
  reason: string;
  version: number;
  effective_at: string;
}

export interface Delegation {
  id: number;
  proposal_id: number;
  shareholder: Person;
  proxy: Person;
  shares: number;
  status: "pending" | "confirmed" | "revoked";
  confirmed_at?: string | null;
  revoked_at?: string | null;
  created_at: string;
}

export interface Credential {
  id: number;
  token: string;
  proposal_id: number;
  shareholder_id: number;
  holder_id: number;
  holder_name: string;
  shares: number;
  status: "issued" | "voided";
  voided_at?: string | null;
  void_reason?: string | null;
  created_at: string;
}

export type Choice = "for" | "against" | "abstain";

export interface Ballot {
  id: number;
  proposal_id: number;
  shareholder_id: number;
  voter_id: number;
  credential_id?: number | null;
  delegation_id?: number | null;
  mode: "credential" | "online";
  choice: Choice;
  shares: number;
  status: "active" | "withdrawn" | "late_rejected";
  rejected_reason?: string | null;
  submitted_at: string;
  resolved_at?: string | null;
}

export interface TallySnapshot {
  proposal_id: number;
  version: number;
  trigger: string;
  status: "open" | "sealed";
  eligible_total: number;
  recused_shares: number;
  absent_shares: number;
  attending_base: number;
  active_shares: number;
  for_shares: number;
  against_shares: number;
  abstain_shares: number;
  participating_shares: number;
  passed: boolean | null;
  rule: string;
  generated_at: string;
}

export interface TallyVersion {
  id: number;
  version: number;
  trigger: string;
  snapshot: TallySnapshot;
  created_at: string;
}

export interface ShareView {
  proposal_id: number;
  shareholder_id: number;
  register_shares: number;
  recused_shares: number;
  attending: boolean;
  delegated_confirmed: number;
  self_available: number;
  proxy_available_breakdown: Array<{
    proxy_id: number;
    proxy_code: string;
    proxy_name: string;
    delegated_shares: number;
    used_shares: number;
    available: number;
  }>;
  self_used: number;
  proxy_used_breakdown: Array<{ proxy_code: string; used_shares: number }>;
}

export interface Note {
  id: number;
  proposal_id?: number | null;
  amendment_group_id?: number | null;
  recipient_id?: number | null;
  title: string;
  body: string;
  created_at: string;
}

export interface Denial {
  id: number;
  proposal_id?: number | null;
  actor_id?: number | null;
  endpoint: string;
  payload_json: string;
  reason_code: string;
  reason_detail: string;
  created_at: string;
}

export interface ReviewCase {
  id: number;
  proposal_id: number;
  requester_id: number;
  title: string;
  detail: string;
  status: "open" | "resolved";
  resolution?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export interface LedgerRow {
  voter_id: number;
  voter_code: string;
  voter_name: string;
  shareholder_id: number;
  shareholder_code: string;
  used_shares: number;
}

// ============================================================ 章程修订联署
export interface AmendmentGroup {
  id: number;
  code: string;
  title: string;
  clause_ref: string;
  acceptance_threshold: number;
  deadline: string;
  status: "collecting" | "processed";
  processed_at?: string | null;
}

export interface AmendmentAssignment {
  shareholder_id: number;
  shares: number;
  preference_rank: number;
  used_fallback: boolean;
}

export interface AmendmentDraftView {
  id: number;
  code: string;
  title: string;
  sponsor_id: number;
  status: "draft" | "collecting" | "amended" | "closed";
  text_revision: number;
  current_text: string;
  content_review: "pending" | "passed" | "cosmetic" | "rejected";
  content_review_note?: string | null;
  first_choice_shares: number;
  first_choice_supporters: number;
  arranged_shares: number;
  arranged_supporters: number;
  arranged_assignments: AmendmentAssignment[];
  threshold: number;
  content_ready: boolean;
  endorsement_ready: boolean;
  register_ready: boolean;
  missing_reasons: string[];
  acceptance: "accepted" | "not_accepted" | null;
}

export interface AmendmentSupport {
  threshold: number;
  first_choice: Record<string, { shares: number; supporters: number }>;
  arranged: Record<string, { shares: number; supporters: number }>;
  arranged_assignments: Record<string, AmendmentAssignment[]>;
  unassigned: Array<{ shareholder_id: number; shares: number; valid_preferences: string[]; reason: string }>;
  fallback_used: Array<AmendmentAssignment & { draft_code: string }>;
  suspended_bindings: Record<string, number[]>;
  invalidated_bindings: Record<string, number[]>;
  first_choice_retained: { people: number; shares: number; active_people: number; rate: number | null };
  invalidated_endorsements: number;
  ineligible_endorsements: number;
  suspended_person_ids: number[];
  conservation: {
    register_total: number;
    active_endorsed_shares: number;
    arranged_shares: number;
    unassigned_shares: number;
    suspended_shares: number;
    守恒核对: boolean;
  };
}

export interface AmendmentGroupView {
  group: AmendmentGroup;
  drafts: AmendmentDraftView[];
  support: AmendmentSupport;
  register: Array<{
    person_id: number;
    code: string;
    name: string;
    shares: number;
    suspended: boolean;
  }>;
  summary: {
    draft_count: number;
    first_choice_accepted_count: number;
    arranged_accepted_count: number;
    first_choice_retained: AmendmentSupport["first_choice_retained"];
    conservation: AmendmentSupport["conservation"];
  };
  strategy_note: string;
}

export interface Endorsement {
  id: number;
  group_id: number;
  shareholder: Person;
  preference: string[];
  bound_revisions: Record<string, number>;
  shares_locked: number;
  mode: "preference_list" | "first_choice_lock";
  status: "active" | "withdrawn" | "invalidated" | "ineligible";
  status_note?: string | null;
  signed_at: string;
  withdrawn_at?: string | null;
}

export interface EligibilityRecord {
  id: number;
  person_id: number;
  person_code: string;
  person_name: string;
  reason: string;
  active: boolean;
  suspended_at: string;
  restored_at?: string | null;
}

export interface AmendmentTextHistory {
  id: number;
  draft_id: number;
  old_revision: number;
  new_revision: number;
  change_kind: "substantive" | "cosmetic";
  old_text: string;
  new_text: string;
  diff_note: string;
  changed_by: number;
  created_at: string;
}

export interface AcceptanceRecord {
  id: number;
  group_id: number;
  draft_id: number;
  first_choice_shares: number;
  first_choice_supporters: number;
  arranged_shares: number;
  arranged_supporters: number;
  arranged_assignments: AmendmentAssignment[];
  content_ready: boolean;
  endorsement_ready: boolean;
  register_ready: boolean;
  missing_reasons: string[];
  decision: "accepted" | "not_accepted";
}

export interface AmendmentReviewCase {
  id: number;
  group_id: number;
  draft_id?: number | null;
  requester_id: number;
  title: string;
  detail: string;
  status: "open" | "resolved";
  resolution?: string | null;
  created_at: string;
  resolved_at?: string | null;
}
