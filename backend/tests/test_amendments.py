"""章程修订互斥提案联署与受理办理的场景测试（全部为虚构规则）。

覆盖题面要求：
- 题面 A/B/C/D 样例的两种合法口径（立即锁首选 P100/Q200/R100；集中安排 P200/R200）；
- 组内份额守恒、不拆分、不跨提案重复计；
- B 撤回、P 截止前实质修改（旧联署失效须重新确认）、排版修复自动续绑；
- 重复签名、同人两端支持不同候选被拒收并留痕；
- 名册资格暂停/恢复；内容审核、联署有效性、名册资格三项闸门；
- 200 份受理线；受理不等于表决通过；
- 截止后只出复核案件，原受理记录保留、不静默挪动联署。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient


def _gid(client: TestClient, headers: dict) -> int:
    rows = client.get("/api/amendments/groups", headers=headers).json()
    return next(g["id"] for g in rows if g["code"] == "G1")


def _view(client: TestClient, headers: dict, gid: int) -> dict:
    return client.get(f"/api/amendments/groups/{gid}/view", headers=headers).json()


def _draft_map(view: dict) -> dict[str, dict]:
    return {d["code"]: d for d in view["drafts"]}


def _sign(client: TestClient, headers: dict, gid: int, preference: list[str],
          mode: str = "preference_list") -> dict:
    return client.post(
        "/api/amendments/endorsements", headers=headers,
        json={"group_id": gid, "preference": preference, "mode": mode},
    )


def _sign_textbook(client: TestClient, auth, gid: int) -> None:
    """题面意愿：A 只支持 P；B 首选 Q 备选 P；C 首选 Q 备选 R；D 只支持 R。"""
    a = auth.headers(client, "A")
    b = auth.headers(client, "B")
    c = auth.headers(client, "C")
    d = auth.headers(client, "D")
    assert _sign(client, a, gid, ["P"]).status_code == 200
    assert _sign(client, b, gid, ["Q", "P"]).status_code == 200
    assert _sign(client, c, gid, ["Q", "R"]).status_code == 200
    assert _sign(client, d, gid, ["R"]).status_code == 200


def _pass_content(client: TestClient, sec: dict, view: dict, codes: list[str]) -> None:
    dm = _draft_map(view)
    for code in codes:
        r = client.post(
            "/api/secretary/amendments/content-review", headers=sec,
            json={"draft_id": dm[code]["id"], "verdict": "passed",
                  "note": f"{code} 文本内容审核通过（虚构）"},
        )
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------- 1. 题面双口径
def test_textbook_sample_two_valid_arrangements(client: TestClient, auth):
    a = auth.headers(client, "A")
    gid = _gid(client, a)
    _sign_textbook(client, auth, gid)

    view = _view(client, a, gid)
    dm = _draft_map(view)
    # 立即锁定首选口径：P100、Q200、R100
    assert dm["P"]["first_choice_shares"] == 100
    assert dm["Q"]["first_choice_shares"] == 200
    assert dm["R"]["first_choice_shares"] == 100
    # 集中安排口径：A、B 给 P；C、D 给 R → P 与 R 均 200，Q 为 0
    assert dm["P"]["arranged_shares"] == 200
    assert dm["R"]["arranged_shares"] == 200
    assert dm["Q"]["arranged_shares"] == 0

    summary = view["summary"]
    assert summary["first_choice_accepted_count"] == 1   # 仅 Q 达 200
    assert summary["arranged_accepted_count"] == 2       # P、R 达 200
    # 首选保留：集中安排后 A、D 仍在首选，B、C 动用了已同意的次选 → 2/4
    retained = summary["first_choice_retained"]
    assert retained["people"] == 2 and retained["active_people"] == 4
    assert retained["rate"] == 0.5

    # 组内份额守恒：安排 + 未安排 = 有效联署份额 = 名册 400
    cons = summary["conservation"]
    assert cons["守恒核对"] is True
    assert cons["arranged_shares"] == 400
    assert cons["unassigned_shares"] == 0
    assert cons["active_endorsed_shares"] == 400

    # 不能造备选：A（只签 P）的份额只可能出现在 P 的安排里
    p_rows = dm["P"]["arranged_assignments"]
    a_id = next(x["id"] for x in client.get("/api/persons", headers=a).json() if x["code"] == "A")
    assert {row["shareholder_id"] for row in p_rows} == {
        x["id"] for x in client.get("/api/persons", headers=a).json() if x["code"] in ("A", "B")
    }
    for code in ("Q", "R"):
        assert a_id not in {row["shareholder_id"] for row in dm[code]["arranged_assignments"]}
    # 所有次选使用都落在股东已签署清单内
    for row in view["support"]["fallback_used"]:
        assert row["used_fallback"] is True and row["preference_rank"] >= 2


# ---------------------------------------------------------------- 2. B 撤回回放
def test_b_withdrawal_recomputes_and_allows_resign(client: TestClient, auth):
    b = auth.headers(client, "B")
    gid = _gid(client, b)
    _sign_textbook(client, auth, gid)

    r = client.post("/api/amendments/endorsements/withdraw", headers=b,
                    json={"group_id": gid})
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"

    view = _view(client, b, gid)
    dm = _draft_map(view)
    # 立即锁首选：P100(A)、Q100(C)、R100(D)
    assert dm["P"]["first_choice_shares"] == 100
    assert dm["Q"]["first_choice_shares"] == 100
    assert dm["R"]["first_choice_shares"] == 100
    # 集中安排：仅 R 能凑满 200（C、D），A 的 100 份保留为未安排，不被挪用
    assert dm["R"]["arranged_shares"] == 200
    assert dm["P"]["arranged_shares"] == 0 and dm["Q"]["arranged_shares"] == 0
    cons = view["summary"]["conservation"]
    assert cons["守恒核对"] is True
    assert cons["arranged_shares"] + cons["unassigned_shares"] == 300
    unassigned = view["support"]["unassigned"]
    assert len(unassigned) == 1 and unassigned[0]["valid_preferences"] == ["P"]

    # B 重新签署后恢复题面状态
    assert _sign(client, b, gid, ["Q", "P"]).status_code == 200
    view = _view(client, b, gid)
    dm = _draft_map(view)
    assert dm["P"]["arranged_shares"] == 200 and dm["R"]["arranged_shares"] == 200
    assert view["summary"]["conservation"]["守恒核对"] is True


# ---------------------------------------------------------------- 3. 实质修改与排版修复
def test_substantive_revision_invalidates_cosmetic_rebinds(client: TestClient, auth):
    a = auth.headers(client, "A")
    sec = auth.headers(client, "SEC")
    gid = _gid(client, a)
    _sign_textbook(client, auth, gid)
    view = _view(client, a, gid)
    p_id = _draft_map(view)["P"]["id"]

    # P 发生实质修改：A([P])、B([Q,P]) 的联署失效；C、D 不受影响
    r = client.post("/api/amendments/drafts/revise", headers=a, json={
        "draft_id": p_id, "change_kind": "substantive",
        "new_text": "第12条第1款修订为：提名门槛降至 2%（实质修改，虚构）",
        "diff_note": "门槛由 3% 改为 2%，权利义务发生实质变化",
    })
    assert r.status_code == 200 and r.json()["text_revision"] == 2
    view = _view(client, a, gid)
    assert view["support"]["invalidated_endorsements"] == 2
    dm = _draft_map(view)
    # 失效联署不计份额：仅剩 C、D 各 100
    assert dm["P"]["first_choice_shares"] == 0
    assert dm["Q"]["first_choice_shares"] == 100
    assert dm["R"]["first_choice_shares"] == 100
    # P 的受理原因明确指向待重新确认
    assert any("失效" in reason for reason in dm["P"]["missing_reasons"])
    # 草案回到 amended，内容审核须重来
    assert dm["P"]["status"] == "amended"
    assert dm["P"]["content_review"] == "pending"

    # 历史文本留痕可审计
    history = client.get(f"/api/amendments/drafts/{p_id}/text-history", headers=sec).json()
    assert history[-1]["change_kind"] == "substantive"

    # 失效状态下重复签署不会撞唯一约束：发起人重新提交后，A、B 阅读新文本重新确认
    r = client.post("/api/amendments/drafts/submit", headers=a, json={"draft_id": p_id})
    assert r.status_code == 200 and r.json()["status"] == "collecting"
    assert _sign(client, a, gid, ["P"]).status_code == 200
    assert _sign(client, auth.headers(client, "B"), gid, ["Q", "P"]).status_code == 200
    view = _view(client, a, gid)
    dm = _draft_map(view)
    assert dm["P"]["arranged_shares"] == 200 and dm["R"]["arranged_shares"] == 200
    assert view["support"]["invalidated_endorsements"] == 0

    # Q 排版修复：含义不变，C、B 的联署自动续绑 r2，仍全部有效
    q_id = _draft_map(view)["Q"]["id"]
    r = client.post("/api/amendments/drafts/revise", headers=auth.headers(client, "B"), json={
        "draft_id": q_id, "change_kind": "cosmetic",
        "new_text": "第 12 条第 1 款修订为：维持 5% 提名门槛；两名以上股东可联名提名。（标点排版修复）",
        "diff_note": "仅调整标点与空格，含义不变",
    })
    assert r.status_code == 200
    view = _view(client, a, gid)
    assert view["support"]["invalidated_endorsements"] == 0
    history = client.get(f"/api/amendments/drafts/{q_id}/text-history", headers=sec).json()
    assert history[-1]["change_kind"] == "cosmetic"
    endorsements = client.get(f"/api/amendments/endorsements?group_id={gid}", headers=sec).json()
    active = [e for e in endorsements if e["status"] == "active"]
    assert len(active) == 4
    assert all(e["bound_revisions"].get("Q") == 2 for e in active if "Q" in e["preference"])


# ---------------------------------------------------------------- 4. 重复签名与同人两端
def test_duplicate_and_cross_candidate_signatures_rejected(client: TestClient, auth):
    a = auth.headers(client, "A")
    gid = _gid(client, a)
    assert _sign(client, a, gid, ["P"]).status_code == 200

    # 重复签名
    r = _sign(client, a, gid, ["P"])
    assert r.status_code == 409 and "DUPLICATE_ENDORSEMENT" in r.json()["detail"]
    # 同人两端支持不同候选：同一有效联署存在时不能改投 R
    r = _sign(client, a, gid, ["R"])
    assert r.status_code == 409 and "DUPLICATE_ENDORSEMENT" in r.json()["detail"]
    # 清单内部重复也被拒
    r = _sign(client, auth.headers(client, "B"), gid, ["Q", "Q"])
    assert r.status_code == 400 and "PREF_DUPLICATE" in r.json()["detail"]

    denials = client.get("/api/denials", headers=a).json()
    assert "DUPLICATE_ENDORSEMENT" in {d["reason_code"] for d in denials}

    # 秘书无权代填联署
    r = _sign(client, auth.headers(client, "SEC"), gid, ["P"])
    assert r.status_code == 403

    # 只有一条 active，A 的 100 份绝不会在两个候选各计一次
    view = _view(client, a, gid)
    dm = _draft_map(view)
    total_first = sum(d["first_choice_shares"] for d in dm.values())
    assert total_first == 100
    assert view["summary"]["conservation"]["守恒核对"] is True


# ---------------------------------------------------------------- 5. 名册资格暂停/恢复
def test_eligibility_suspension_and_restore(client: TestClient, auth):
    c = auth.headers(client, "C")
    sec = auth.headers(client, "SEC")
    gid = _gid(client, c)
    _sign_textbook(client, auth, gid)

    r = client.post("/api/secretary/amendments/eligibility", headers=sec, json={
        "group_id": gid, "person_code": "C", "suspend": True,
        "reason": "名册资格复核暂停（虚构回放）",
    })
    assert r.status_code == 200 and r.json()["ok"] is True

    view = _view(client, c, gid)
    dm = _draft_map(view)
    assert view["support"]["ineligible_endorsements"] == 1
    # C 的 100 份退出：立即锁首选 Q 只剩 B 的 100
    assert dm["Q"]["first_choice_shares"] == 100
    # 集中安排：A、B 凑满 P；D 未安排；R 受名册资格闸门阻断（C 的暂停联署仍绑定 R）
    assert dm["P"]["arranged_shares"] == 200
    assert any("名册资格未齐" in x for x in dm["R"]["missing_reasons"])
    assert view["summary"]["conservation"]["守恒核对"] is True

    # 暂停期间签署被拒
    r = _sign(client, c, gid, ["R"])
    assert r.status_code == 403 and "ELIGIBILITY_SUSPENDED" in r.json()["detail"]

    # 恢复后旧联署不自动复活，须 C 本人重新签署
    r = client.post("/api/secretary/amendments/eligibility", headers=sec, json={
        "group_id": gid, "person_code": "C", "suspend": False, "reason": "复核完成恢复",
    })
    assert r.status_code == 200
    view = _view(client, c, gid)
    assert view["support"]["ineligible_endorsements"] == 1  # 历史行保留
    assert dm["R"]["first_choice_shares"] == 100  # D 的支持仍在
    assert _sign(client, c, gid, ["Q", "R"]).status_code == 200
    view = _view(client, c, gid)
    dm = _draft_map(view)
    assert dm["P"]["arranged_shares"] == 200 and dm["R"]["arranged_shares"] == 200


# ---------------------------------------------------------------- 6. 三项闸门与受理
def test_three_gates_and_acceptance_threshold(client: TestClient, auth):
    a = auth.headers(client, "A")
    sec = auth.headers(client, "SEC")
    gid = _gid(client, a)
    _sign_textbook(client, auth, gid)

    # 未做内容审核：即便集中安排达 200，三项未齐也不得受理
    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    r = client.post("/api/secretary/amendments/deadline", headers=sec,
                    json={"group_id": gid, "new_deadline": past})
    assert r.status_code == 200
    view = _view(client, a, gid)
    assert view["group"]["status"] == "processed"
    for d in view["drafts"]:
        assert d["acceptance"] == "not_accepted"
        assert any("内容审核未齐" in reason for reason in d["missing_reasons"])

    # 受理记录已定格；截止后写操作全部被拒
    r = _sign(client, a, gid, ["P"])
    assert r.status_code == 409 and "GROUP_PROCESSED" in r.json()["detail"]
    r = client.post("/api/amendments/endorsements/withdraw", headers=a,
                    json={"group_id": gid})
    assert r.status_code == 409 and "GROUP_PROCESSED" in r.json()["detail"]


def test_accepted_when_all_gates_ready_and_threshold_met(client: TestClient, auth):
    a = auth.headers(client, "A")
    sec = auth.headers(client, "SEC")
    aud = auth.headers(client, "AUD")
    gid = _gid(client, a)
    _sign_textbook(client, auth, gid)
    view = _view(client, a, gid)
    _pass_content(client, sec, view, ["P", "Q", "R"])

    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    client.post("/api/secretary/amendments/deadline", headers=sec,
                json={"group_id": gid, "new_deadline": past})
    view = _view(client, a, gid)
    dm = _draft_map(view)
    # 集中安排 P、R 达 200 且三闸齐备 → 受理；Q 集中口径 0 → 不受理并说明缺口
    assert dm["P"]["acceptance"] == "accepted"
    assert dm["R"]["acceptance"] == "accepted"
    assert dm["Q"]["acceptance"] == "not_accepted"
    assert any("缺口 200" in reason for reason in dm["Q"]["missing_reasons"])
    # 受理记录同时保留立即锁首选口径（Q 在该口径下恰为 200）
    records = client.get(
        f"/api/secretary/amendments/acceptance-records?group_id={gid}", headers=aud
    ).json()
    q_record = next(x for x in records if x["draft_id"] == dm["Q"]["id"])
    assert q_record["first_choice_shares"] == 200 and q_record["arranged_shares"] == 0
    assert q_record["decision"] == "not_accepted"

    # 截止后只出复核案件；答复不改变原受理记录
    r = client.post("/api/amendments/reviews", headers=a, json={
        "group_id": gid, "draft_id": dm["Q"]["id"],
        "title": "请求复核 Q 的联署安排",
        "detail": "认为立即锁首选口径下 Q 已达 200，请求说明",
    })
    assert r.status_code == 200
    case_id = r.json()["id"]
    r = client.post("/api/amendments/reviews/resolve", headers=aud, json={
        "case_id": case_id,
        "resolution": "两种口径均已留痕：本次办理采用截止集中安排，Q 集中口径未达线，维持原受理记录",
    })
    assert r.status_code == 200
    records_after = client.get(
        f"/api/secretary/amendments/acceptance-records?group_id={gid}", headers=aud
    ).json()
    assert records_after == records


# ---------------------------------------------------------------- 7. 草案生命周期与锁定模式
def test_draft_lifecycle_and_lock_mode(client: TestClient, auth):
    a = auth.headers(client, "A")
    b = auth.headers(client, "B")
    gid = _gid(client, a)

    # 新草案：起草后未提交不能联署
    r = client.post("/api/amendments/drafts", headers=a, json={
        "group_id": gid, "code": "S", "title": "候选S：累计投票制（虚构）",
        "text": "第12条新增第3款：董事选举实行累积投票制。",
    })
    assert r.status_code == 200 and r.json()["status"] == "draft"
    r = _sign(client, b, gid, ["S"])
    assert r.status_code == 400 and "DRAFT_NOT_COLLECTING" in r.json()["detail"]

    view = _view(client, a, gid)
    s_id = _draft_map(view)["S"]["id"]
    # 非发起人不能提交
    r = client.post("/api/amendments/drafts/submit", headers=b, json={"draft_id": s_id})
    assert r.status_code == 403 and "NOT_SPONSOR" in r.json()["detail"]
    assert client.post("/api/amendments/drafts/submit", headers=a,
                       json={"draft_id": s_id}).status_code == 200
    assert _sign(client, b, gid, ["S"]).status_code == 200

    # 立即锁定首选模式不允许带备选
    r = _sign(client, auth.headers(client, "C"), gid, ["Q", "R"],
              mode="first_choice_lock")
    assert r.status_code == 400 and "BAD_LOCK_MODE" in r.json()["detail"]
    r = _sign(client, auth.headers(client, "C"), gid, ["Q"],
              mode="first_choice_lock")
    assert r.status_code == 200 and r.json()["mode"] == "first_choice_lock"


# ---------------------------------------------------------------- 8. 权限与隐私
def test_endorsement_privacy_and_auditor_readonly(client: TestClient, auth):
    a = auth.headers(client, "A")
    b = auth.headers(client, "B")
    aud = auth.headers(client, "AUD")
    gid = _gid(client, a)
    _sign_textbook(client, auth, gid)

    mine = client.get(f"/api/amendments/endorsements?group_id={gid}", headers=b).json()
    assert {e["shareholder"]["code"] for e in mine} == {"B"}
    all_rows = client.get(f"/api/amendments/endorsements?group_id={gid}", headers=aud).json()
    assert len(all_rows) == 4

    # 复核端不能做内容审核（秘书专属）
    view = _view(client, a, gid)
    r = client.post("/api/secretary/amendments/content-review", headers=aud, json={
        "draft_id": _draft_map(view)["P"]["id"], "verdict": "passed",
    })
    assert r.status_code == 403
