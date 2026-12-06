export const COLLECTION_FINISHED_EVENT = "setadscope:collection-finished";

function formatNumber(value) {
  return new Intl.NumberFormat("fa-IR").format(value);
}

export function formatElapsedDuration(state) {
  const startedAt = Date.parse(state?.started_at || "");
  const finishedAt = Date.parse(state?.finished_at || "");
  if (!Number.isFinite(startedAt) || !Number.isFinite(finishedAt)) return null;

  const totalSeconds = Math.max(0, Math.floor((finishedAt - startedAt) / 1000));
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const parts = [];

  if (hours) parts.push(formatNumber(hours) + " ساعت");
  if (minutes) parts.push(formatNumber(minutes) + " دقیقه");
  if (seconds && !hours) parts.push(formatNumber(seconds) + " ثانیه");
  if (!parts.length) parts.push("۰ ثانیه");
  return parts.join(" و ");
}

export function announceCollectionFinished(state) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(COLLECTION_FINISHED_EVENT, {
    detail: {
      started_at: state?.started_at || null,
      finished_at: state?.finished_at || null,
      status: state?.status || "unknown",
    },
  }));
}
