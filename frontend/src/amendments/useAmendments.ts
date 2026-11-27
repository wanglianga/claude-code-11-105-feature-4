import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type {
  AcceptanceRecord,
  AmendmentGroup,
  AmendmentGroupView,
  AmendmentReviewCase,
  Denial,
  EligibilityRecord,
  Endorsement,
  Note,
} from "../types";

export function useAmendmentData(role: "shareholder" | "secretary" | "auditor") {
  const [groups, setGroups] = useState<AmendmentGroup[]>([]);
  const [gid, setGid] = useState<number | null>(null);
  const [view, setView] = useState<AmendmentGroupView | null>(null);
  const [endorsements, setEndorsements] = useState<Endorsement[]>([]);
  const [eligibility, setEligibility] = useState<EligibilityRecord[]>([]);
  const [reviews, setReviews] = useState<AmendmentReviewCase[]>([]);
  const [records, setRecords] = useState<AcceptanceRecord[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [denials, setDenials] = useState<Denial[]>([]);

  useEffect(() => {
    api.amendmentGroups().then((rows) => {
      setGroups(rows);
      if (rows.length) setGid((cur) => cur ?? rows[0].id);
    });
  }, []);

  const reload = useCallback(async () => {
    if (gid === null) return;
    const [v, e, el, rv, ar, n, dn] = await Promise.all([
      api.amendmentGroupView(gid),
      api.endorsements(gid).catch(() => [] as Endorsement[]),
      api.eligibilityList(gid).catch(() => [] as EligibilityRecord[]),
      api.amendmentReviews(gid).catch(() => [] as AmendmentReviewCase[]),
      role === "auditor"
        ? api.acceptanceRecords(gid).catch(() => [] as AcceptanceRecord[])
        : Promise.resolve([] as AcceptanceRecord[]),
      api.notes().catch(() => [] as Note[]),
      api.denials().catch(() => [] as Denial[]),
    ]);
    setView(v);
    setEndorsements(e);
    setEligibility(el);
    setReviews(rv);
    setRecords(ar);
    setNotes(n.filter((x) => x.amendment_group_id === gid));
    setDenials(dn.filter((x) => x.endpoint.includes("/amendment")));
  }, [gid, role]);

  useEffect(() => {
    reload();
    const t = setInterval(reload, 5000);
    return () => clearInterval(t);
  }, [reload]);

  return { groups, gid, setGid, view, endorsements, eligibility, reviews, records, notes, denials, reload };
}
