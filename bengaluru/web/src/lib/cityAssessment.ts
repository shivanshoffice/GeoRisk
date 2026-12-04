import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Aoi } from "./store";
import type { SessionUpload } from "./observations";
import { reweightArea } from "./areaScoring";

export function useCityAssessment(aoi: Aoi | null, enabled: boolean, upload?: SessionUpload) {
  const uploadId = upload?.id;
  const [adjustment, setAdjustment] = useState<{ aoi: Aoi; uploadId?: string; weights: Record<string, number> }>();
  const local = adjustment?.aoi === aoi && adjustment?.uploadId === uploadId ? adjustment : undefined;
  const query = useQuery({
    queryKey: ["report", aoi?.geometry, aoi?.bufferM, upload?.id],
    queryFn: ({ signal }) => api.analyze(aoi!.geometry, aoi!.bufferM, signal, upload?.observations),
    enabled: enabled && !!aoi,
    staleTime: Infinity,
    gcTime: upload ? 0 : 30 * 60_000,
    retry: 0,
    placeholderData: (previous) => !upload && !previous?.scenario ? previous : undefined,
  });
  const data = useMemo(() => query.data && local && !query.isPlaceholderData ?
    reweightArea(query.data, local.weights) : query.data, [query.data, query.isPlaceholderData, local]);
  return {
    ...query, data,
    setParameterWeight: (key: string, weight: number) => {
      if (!aoi) return;
      setAdjustment((previous) => ({ aoi, uploadId, weights: {
        ...(previous?.aoi === aoi && previous.uploadId === uploadId ? previous.weights : {}), [key]: weight,
      } }));
    },
    resetParameterWeights: () => setAdjustment(undefined),
  };
}
