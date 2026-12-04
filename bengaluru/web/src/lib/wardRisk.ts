import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type WardRisk } from "./api";

export type RankedWard = WardRisk & { score: number | null; rank: number | null };

export function rankWards(wards: WardRisk[], weights: Record<string, number>): RankedWard[] {
  const ranked = wards.map((ward) => {
    let numerator = 0;
    let denominator = 0;
    for (const [key, weight] of Object.entries(weights)) {
      const score = ward.scores[key];
      if (score == null || weight <= 0) continue;
      numerator += score * weight;
      denominator += weight;
    }
    return { ...ward, score: denominator ? Math.round(numerator / denominator * 10) / 10 : null };
  });
  ranked.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || a.id - b.id);
  return ranked.map((ward, index) => ({ ...ward, rank: ward.score == null ? null : index + 1 }));
}

export function useWardRisk(enabled: boolean, version: string | null) {
  const [overrides, setOverrides] = useState<Record<string, number>>();
  const [selection, setSelection] = useState<{ id: number; fit: boolean }>();
  const index = useQuery({
    queryKey: ["ward-risk", version],
    queryFn: ({ signal }) => api.wardRisk(signal),
    enabled,
    staleTime: Infinity,
  });
  const evidence = useQuery({
    queryKey: ["ward-risk-evidence", version, selection?.id],
    queryFn: ({ signal }) => api.wardRiskEvidence(selection!.id, signal),
    enabled: enabled && !!selection,
    staleTime: Infinity,
  });
  const groups = index.data?.groups;
  const weights = useMemo(() => overrides ?? (groups &&
    Object.fromEntries(Object.entries(groups).map(([key, group]) => [key, group.weight]))), [groups, overrides]);
  const rankings = useMemo(() => weights && index.data ? rankWards(index.data.wards, weights) : [], [index.data, weights]);
  return {
    index, evidence, groups, weights, rankings, selection,
    choose: (id: number, fit = false) => setSelection({ id, fit }),
    clearSelection: () => setSelection(undefined),
    setWeight: (key: string, value: number) => {
      if (!weights) return;
      const next = { ...weights, [key]: value };
      if (Object.values(next).some(Boolean)) setOverrides(next);
    },
    resetWeights: () => setOverrides(undefined),
  };
}

export type WardRiskWorkspace = ReturnType<typeof useWardRisk>;
