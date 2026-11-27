import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Card, DenialsPanel, Notice, NotesPanel, StatusBadge, useNotice } from "../components";
import type {
  AcceptanceRecord,
  AmendmentDraftView,
  AmendmentGroup,
  AmendmentGroupView,
  AmendmentReviewCase,
  Denial,
  EligibilityRecord,
  Endorsement,
  Note,
} from "../types";

// ---------------------------------------------------------------- 组选择
export function AmendmentGroupPicker({
  groups,
  value,
  onChange,
}: {
  groups: AmendmentGroup[];
  value: number | null;
  onChange: (id: number) => void;
}) {
  return (
    <div className="pill-row">
      {groups.map((g) => (
        <button key={g.id} className={value === g.id ? "active" : ""} onClick={() => onChange(g.id)}>
          {g.code} {g.status === "processed" ? "🔒" : ""}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- 总览：双口径 + 守恒
export function AmendmentOverview({ view }: { view: AmendmentGroupView }) {
  const { group, summary, support, strategy_note } = view;
  const cons = summary.conservation;
  return (
    <Card title={`${group.code} · ${group.title}（${group.clause_ref}）`}>
      <p className="muted" style={{ marginTop: 0 }}>
        受理门槛：每份候选至少 <strong>{group.acceptance_threshold}</strong> 份额（虚构）· 截止：
        {new Date(group.deadline).toLocaleString()} · <StatusBadge value={group.status} />
      </p>
      <div className="grid cols-3">
        <div className="stat">
          <div className="k">达标数 · 立即锁定首选</div>
          <div className="v against">{summary.first_choice_accepted_count}</div>
        </div>
        <div className="stat">
          <div className="k">达标数 · 截止集中安排</div>
          <div className="v for">{summary.arranged_accepted_count}</div>
        </div>
        <div className="stat">
          <div className="k">首选保留率（集中安排后仍落首选）</div>
          <div className="v">
            {summary.first_choice_retained.people}/{summary.first_choice_retained.active_people}
            {summary.first_choice_retained.rate !== null &&
              `（${(summary.first_choice_retained.rate * 100).toFixed(0)}%）`}
          </div>
        </div>
      </div>
      <p className="muted" style={{ marginBottom: 6 }}>{strategy_note}</p>
      <table>
        <thead>
          <tr>
            <th>守恒核对项</th>
            <th>名册总额</th>
            <th>有效联署</th>
            <th>已安排</th>
            <th>未安排（保留不挪用）</th>
            <th>暂停不计</th>
            <th>守恒</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>组内份额（全份、不拆分、不重复）</td>
            <td>{cons.register_total}</td>
            <td>{cons.active_endorsed_shares}</td>
            <td>{cons.arranged_shares}</td>
            <td>{cons.unassigned_shares}</td>
            <td>{cons.suspended_shares}</td>
            <td>{cons["守恒核对"] ? "✅ 守恒" : "❌ 异常"}</td>
          </tr>
        </tbody>
      </table>
      <p className="muted" style={{ marginBottom: 0 }}>
        失效待重签联署 {support.invalidated_endorsements} 条 · 资格暂停不计 {support.ineligible_endorsements} 条 ·
        动用已同意次选的安排 {support.fallback_used.length} 笔（未同意的备选秘书不得代填）
      </p>
    </Card>
  );
}

// ---------------------------------------------------------------- 候选草案表
export function DraftsTable({
  view,
  personMap,
}: {
  view: AmendmentGroupView;
  personMap: Map<number, string>;
}) {
  return (
    <Card title="互斥候选提案：双口径支持度与三项受理闸门（受理 ≠ 表决通过）">
      <table>
        <thead>
          <tr>
            <th>候选</th>
            <th>文本</th>
            <th>内容审核</th>
            <th>立即锁首选</th>
            <th>集中安排</th>
            <th>三闸</th>
            <th>受理结论 / 未达标原因</th>
          </tr>
        </thead>
        <tbody>
          {view.drafts.map((d) => (
            <tr key={d.id}>
              <td>
                <strong>{d.code}</strong>
                <br />
                <span className="muted">{d.title}</span>
                <br />
                发起人 {personMap.get(d.sponsor_id)} · <StatusBadge value={d.status} />
              </td>
              <td className="muted" style={{ maxWidth: 260 }}>
                r{d.text_revision}
                <br />
                {d.current_text}
              </td>
              <td>
                <StatusBadge value={d.content_review} />
                {d.content_review_note && <div className="muted">{d.content_review_note}</div>}
              </td>
              <td>
                {d.first_choice_shares} 份
                <br />
                <span className="muted">{d.first_choice_supporters} 人</span>
              </td>
              <td>
                <strong className={d.arranged_shares >= d.threshold ? "choice-for" : ""}>
                  {d.arranged_shares}
                </strong>{" "}
                / {d.threshold}
                <br />
                <span className="muted">{d.arranged_supporters} 人</span>
              </td>
              <td>
                <Gate ok={d.content_ready} label="内容" />
                <Gate ok={d.endorsement_ready} label="联署" />
                <Gate ok={d.register_ready} label="资格" />
              </td>
              <td style={{ maxWidth: 300 }}>
                {d.acceptance ? (
                  <StatusBadge value={d.acceptance} />
                ) : (
                  <span className="muted">待截止办理</span>
                )}
                {d.missing_reasons.length > 0 && (
                  <ul className="muted" style={{ margin: "6px 0 0", paddingLeft: 16 }}>
                    {d.missing_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function Gate({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span style={{ marginRight: 6 }}>
      {label}
      {ok ? " ✅" : " ❌"}
    </span>
  );
}

// ---------------------------------------------------------------- 股东端：起草/联署
export function ShareholderAmendmentCard({
  view,
  endorsements,
  reload,
}: {
  view: AmendmentGroupView;
  endorsements: Endorsement[];
  reload: () => void;
}) {
  const { person } = useAuth();
  const notice = useNotice();
  const processed = view.group.status === "processed";
  const inRegister = view.register.some((r) => r.code === person?.code);
  const mine = endorsements.filter((e) => e.group_id === view.group.id);
  const activeMine = mine.find((e) => e.status === "active");

  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [mode, setMode] = useState<"preference_list" | "first_choice_lock">("preference_list");
  const [reviseDraft, setReviseDraft] = useState<number | null>(null);
  const [newText, setNewText] = useState("");
  const [changeKind, setChangeKind] = useState<"substantive" | "cosmetic">("substantive");
  const [diffNote, setDiffNote] = useState("");

  const collecting = view.drafts.filter((d) => d.status === "collecting");

  return (
    <div className="grid cols-2">
      <Card title="发起章程修订草案（联署绑定确切文本）">
        {!inRegister && <p className="muted">你不在本组本次名册内，不能发起或联署。</p>}
        <label>候选代码</label>
        <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="如 S" />
        <label>标题</label>
        <input value={title} onChange={(e) => setTitle(e.target.value)} />
        <label>确切修订文本</label>
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <div style={{ marginTop: 8 }}>
          <button
            disabled={processed || !inRegister}
            onClick={() =>
              notice.run(async () => {
                await api.createDraft(view.group.id, code, title, text);
                setCode("");
                setTitle("");
                setText("");
                reload();
              }, "草案已起草，提交后进入联署征集")
            }
          >
            起草
          </button>
        </div>

        <h3>我发起的草案：提交征集 / 文本修订</h3>
        <table>
          <tbody>
            {view.drafts
              .filter((d) => d.sponsor_id === person?.id)
              .map((d) => (
                <tr key={d.id}>
                  <td>
                    {d.code} r{d.text_revision} <StatusBadge value={d.status} />
                  </td>
                  <td>
                    {(d.status === "draft" || d.status === "amended") && !processed && (
                      <button
                        className="secondary"
                        onClick={() =>
                          notice.run(async () => {
                            await api.submitDraft(d.id);
                            reload();
                          }, "已提交，进入联署征集")
                        }
                      >
                        提交征集
                      </button>
                    )}
                    <button
                      className="ghost"
                      disabled={processed}
                      onClick={() => {
                        setReviseDraft(reviseDraft === d.id ? null : d.id);
                        setNewText(d.current_text);
                      }}
                    >
                      修订文本
                    </button>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
        {reviseDraft !== null && (
          <div>
            <label>新文本</label>
            <textarea rows={3} value={newText} onChange={(e) => setNewText(e.target.value)} />
            <label>变更性质</label>
            <select value={changeKind} onChange={(e) => setChangeKind(e.target.value as typeof changeKind)}>
              <option value="substantive">实质修改（旧联署失效，须重新确认）</option>
              <option value="cosmetic">排版修复（含义不变，自动续绑）</option>
            </select>
            <label>差异说明</label>
            <input value={diffNote} onChange={(e) => setDiffNote(e.target.value)} />
            <div style={{ marginTop: 8 }}>
              <button
                onClick={() =>
                  notice.run(async () => {
                    await api.reviseDraft(reviseDraft, newText, changeKind, diffNote);
                    setReviseDraft(null);
                    reload();
                  }, changeKind === "substantive" ? "实质修改已记录，旧联署失效待重签" : "排版修复已记录，联署自动续绑")
                }
              >
                提交修订
              </button>
            </div>
          </div>
        )}
      </Card>

      <Card title="联署征集：全部名册份额只支持一份，可签有序备选清单">
        {processed && <p className="muted">本组已截止受理，仅可提出复核案件，联署与撤回均已关闭。</p>}
        <p className="muted" style={{ marginTop: 0 }}>
          点击候选按偏好序次加入清单（第 1 位即首选）；只给首选则清单长度为 1。
          秘书不能代填未同意的备选，也不能临时造备选。
        </p>
        <div className="pill-row">
          {collecting.map((d) => (
            <button
              key={d.id}
              className="secondary"
              disabled={processed || picked.includes(d.code)}
              onClick={() => setPicked((p) => [...p, d.code])}
            >
              加入 {d.code}
            </button>
          ))}
        </div>
        <div>
          当前偏好序次：
          {picked.length === 0 && <span className="muted"> 未选择</span>}
          {picked.map((code, i) => (
            <span key={code} className="badge issued" style={{ marginRight: 6 }}>
              {i + 1}. {code}{" "}
              <button
                className="ghost"
                style={{ padding: "0 6px", marginLeft: 4 }}
                onClick={() => setPicked((p) => p.filter((x) => x !== code))}
              >
                ×
              </button>
            </span>
          ))}
        </div>
        <label>组织方式</label>
        <select value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
          <option value="preference_list">有序备选清单（截止集中安排时可用次选）</option>
          <option value="first_choice_lock">立即锁定首选（不提供备选）</option>
        </select>
        <div style={{ marginTop: 8 }}>
          <button
            disabled={processed || !inRegister || picked.length === 0}
            onClick={() =>
              notice.run(async () => {
                await api.signEndorsement(view.group.id, mode === "first_choice_lock" ? [picked[0]] : picked, mode);
                setPicked([]);
                reload();
              }, "联署已签署：同一份额不拆分、不跨提案重复计")
            }
          >
            签署联署
          </button>
          {activeMine && (
            <button
              className="danger"
              style={{ marginLeft: 8 }}
              disabled={processed}
              onClick={() =>
                notice.run(async () => {
                  await api.withdrawEndorsement(view.group.id);
                  reload();
                }, "联署已撤回，留痕保留，截止前可重新签署")
              }
            >
              撤回我的联署
            </button>
          )}
        </div>

        <h3>我的联署记录（含撤回/失效留痕）</h3>
        <table>
          <tbody>
            {mine.length === 0 && (
              <tr>
                <td className="muted">暂无联署</td>
              </tr>
            )}
            {mine.map((e) => (
              <tr key={e.id}>
                <td>
                  {e.preference.join(" > ")} · {e.shares_locked} 份 · <StatusBadge value={e.status} />
                  <div className="muted">{e.status_note ?? ""}</div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- 秘书端：审核/资格/截止
export function SecretaryAmendmentCard({
  view,
  eligibility,
  reload,
}: {
  view: AmendmentGroupView;
  eligibility: EligibilityRecord[];
  reload: () => void;
}) {
  const notice = useNotice();
  const processed = view.group.status === "processed";
  const [minutes, setMinutes] = useState(1);
  const [reason, setReason] = useState("名册资格复核暂停（虚构）");

  return (
    <div className="grid cols-2">
      <Card title="内容审核（三项闸门之一；排版修复由发起人记录）">
        <table>
          <tbody>
            {view.drafts.map((d: AmendmentDraftView) => (
              <tr key={d.id}>
                <td>
                  {d.code} r{d.text_revision} <StatusBadge value={d.content_review} />
                </td>
                <td>
                  <button
                    className="secondary"
                    disabled={processed}
                    onClick={() =>
                      notice.run(async () => {
                        await api.reviewContent(d.id, "passed", "文本符合虚构章程形式要求");
                        reload();
                      }, `${d.code} 内容审核通过`)
                    }
                  >
                    通过
                  </button>
                  <button
                    className="danger"
                    style={{ marginLeft: 6 }}
                    disabled={processed}
                    onClick={() =>
                      notice.run(async () => {
                        await api.reviewContent(d.id, "rejected", "文本要件不齐，退回修改（虚构）");
                        reload();
                      }, `${d.code} 内容审核不通过`)
                    }
                  >
                    驳回
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <h3>截止控制（演示：N 分钟后截止，负数立即截止并触发受理办理）</h3>
        <div className="row">
          <div>
            <label>N 分钟</label>
            <input type="number" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} />
          </div>
          <button
            className="secondary"
            disabled={processed}
            onClick={() =>
              notice.run(async () => {
                const d = new Date(Date.now() + minutes * 60000);
                await api.adjustAmendmentDeadline(view.group.id, d.toISOString());
                reload();
              }, "截止时间已调整")
            }
          >
            调整截止
          </button>
        </div>
      </Card>

      <Card title="名册资格确认（暂停期间联署不计份额，恢复后须本人重签）">
        <table>
          <thead>
            <tr>
              <th>股东</th>
              <th>名册份额</th>
              <th>资格</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {view.register.map((r) => (
              <tr key={r.person_id}>
                <td>
                  {r.name}（{r.code}）
                </td>
                <td>{r.shares}</td>
                <td>{r.suspended ? <StatusBadge value="ineligible" /> : <StatusBadge value="active" />}</td>
                <td>
                  {r.suspended ? (
                    <button
                      className="secondary"
                      disabled={processed}
                      onClick={() =>
                        notice.run(async () => {
                          await api.setEligibility(view.group.id, r.code, false, "复核完成恢复");
                          reload();
                        }, `${r.code} 资格已恢复，旧联署不自动复活`)
                      }
                    >
                      恢复
                    </button>
                  ) : (
                    <button
                      className="danger"
                      disabled={processed}
                      onClick={() =>
                        notice.run(async () => {
                          await api.setEligibility(view.group.id, r.code, true, reason);
                          reload();
                        }, `${r.code} 资格已暂停，其联署不计份额`)
                      }
                    >
                      暂停
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <label>暂停原因</label>
        <input value={reason} onChange={(e) => setReason(e.target.value)} />
        <h3>暂停/恢复留痕</h3>
        {eligibility.length === 0 && <p className="muted">暂无资格变更</p>}
        {eligibility.map((r) => (
          <div key={r.id} className="note-item">
            {r.person_code} · {r.reason} · {r.active ? "暂停中" : "已恢复"}
            <div className="time">{new Date(r.suspended_at).toLocaleString()}</div>
          </div>
        ))}
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- 复核
export function AmendmentReviewCard({
  view,
  reviews,
  reload,
  readonly: auditor,
}: {
  view: AmendmentGroupView;
  reviews: AmendmentReviewCase[];
  reload: () => void;
  readonly?: boolean;
}) {
  const notice = useNotice();
  const [title, setTitle] = useState("");
  const [detail, setDetail] = useState("");
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const processed = view.group.status === "processed";
  return (
    <Card title="截止后复核通道（只登记与答复，不回写原受理记录、不挪动联署）">
      {!processed && <p className="muted">联署征集未截止，暂无复核通道；截止前可直接撤回或重新签署。</p>}
      {processed && !auditor && (
        <div>
          <label>复核事项标题</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
          <label>复核说明</label>
          <textarea rows={2} value={detail} onChange={(e) => setDetail(e.target.value)} />
          <div style={{ marginTop: 8 }}>
            <button
              onClick={() =>
                notice.run(async () => {
                  await api.createAmendmentReview(view.group.id, null, title, detail);
                  setTitle("");
                  setDetail("");
                  reload();
                }, "复核案件已登记")
              }
            >
              提出复核
            </button>
          </div>
        </div>
      )}
      {reviews.length === 0 && <p className="muted">暂无复核案件</p>}
      {reviews.map((c) => (
        <div key={c.id} className="note-item">
          <div className="t">
            {c.title} <StatusBadge value={c.status} />
          </div>
          <div>{c.detail}</div>
          {c.resolution && <p className="muted">答复：{c.resolution}</p>}
          {auditor && c.status === "open" && (
            <div className="row" style={{ marginTop: 8 }}>
              <div>
                <input
                  placeholder="复核答复（维持原受理记录，不改数据）"
                  value={answers[c.id] ?? ""}
                  onChange={(e) => setAnswers((s) => ({ ...s, [c.id]: e.target.value }))}
                />
              </div>
              <button
                onClick={() =>
                  notice.run(async () => {
                    await api.resolveAmendmentReview(c.id, answers[c.id] ?? "维持原受理记录");
                    reload();
                  }, "复核已答复，原受理记录保持不变")
                }
              >
                答复
              </button>
            </div>
          )}
        </div>
      ))}
    </Card>
  );
}

// ---------------------------------------------------------------- 复核端：受理记录只读
export function AcceptanceRecordsCard({ records }: { records: AcceptanceRecord[] }) {
  return (
    <Card title="受理记录只读核验（截止定格，复核不改写）">
      {records.length === 0 && <p className="muted">本组尚未截止，暂无受理记录。</p>}
      <table>
        <thead>
          <tr>
            <th>候选</th>
            <th>立即锁首选</th>
            <th>集中安排</th>
            <th>三闸</th>
            <th>结论</th>
            <th>未达标原因</th>
          </tr>
        </thead>
        <tbody>
          {records.map((r) => (
            <tr key={r.id}>
              <td>{r.draft_id}</td>
              <td>
                {r.first_choice_shares} 份 / {r.first_choice_supporters} 人
              </td>
              <td>
                {r.arranged_shares} 份 / {r.arranged_supporters} 人
              </td>
              <td>
                <Gate ok={r.content_ready} label="内容" />
                <Gate ok={r.endorsement_ready} label="联署" />
                <Gate ok={r.register_ready} label="资格" />
              </td>
              <td>
                <StatusBadge value={r.decision} />
              </td>
              <td className="muted" style={{ maxWidth: 320 }}>
                {r.missing_reasons.join("；") || "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export function AmendmentNotice({ notice }: { notice: ReturnType<typeof useNotice> }) {
  return <Notice error={notice.error} success={notice.success} />;
}

export function AmendmentNotesCard({ notes }: { notes: Note[] }) {
  return (
    <div>
      <NotesPanel notes={notes} />
    </div>
  );
}

export function AmendmentDenialsCard({ denials }: { denials: Denial[] }) {
  return (
    <div>
      <DenialsPanel denials={denials} />
    </div>
  );
}
