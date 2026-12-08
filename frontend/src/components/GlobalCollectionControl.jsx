import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, LoaderCircle, RefreshCw, X } from "lucide-react";
import {
  collectionOperation,
  getGlobalCollectionStatus,
} from "../services/api";
import { notifyToast } from "../utils/toast";
import CollectionRunButton from "./CollectionRunButton";
import CollectionWait from "./CollectionWait";
import "./GlobalCollectionControl.css";
import { announceCollectionFinished, formatElapsedDuration } from "../utils/collection";

function formatNumber(value) {
  if (value === null || value === undefined || value === "") return "—";
  return new Intl.NumberFormat("fa-IR").format(value);
}

export default function GlobalCollectionControl({ apiOnline }) {
  const label = "به‌روزرسانی سراسری";
  const [state, setState] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [failuresOpen, setFailuresOpen] = useState(false);
  const [dismissedRun, setDismissedRun] = useState(null);
  const [startedHere, setStartedHere] = useState(false);
  const requestVersion = useRef(0);
  const activeRunRef = useRef(null);

  const isRunning = state?.status === "running";
  const duration = formatElapsedDuration(state);
  const runId = state?.started_at || null;
  const failedSources = Array.isArray(state?.failed_sources) ? state.failed_sources : [];
  const progress = Math.max(
    0,
    Math.min(100, Number(state?.overall_progress_percent ?? state?.progress_percent ?? 0)),
  );
  const showStatus = isRunning
    || (["completed_with_errors", "failed", "cancelled"].includes(state?.status) && dismissedRun !== runId)
    || (
      startedHere
      && ["completed", "completed_with_errors"].includes(state?.status)
      && dismissedRun !== runId
    );

  useEffect(() => {
    let active = true;
    let requestInFlight = false;

    async function refreshStatus() {
      if (requestInFlight) return;
      requestInFlight = true;
      const version = requestVersion.current;
      try {
        const next = await getGlobalCollectionStatus();
        if (next.status === "running" && next.started_at) activeRunRef.current = next.started_at;
        if (
          ["completed", "completed_with_errors", "failed", "cancelled"].includes(next.status)
          && next.started_at
          && activeRunRef.current === next.started_at
        ) {
          announceCollectionFinished(next);
          activeRunRef.current = null;
        }
        if (active && version === requestVersion.current) setState(next);
      } catch {
        // Keep the last known state visible during temporary API interruptions.
      } finally {
        requestInFlight = false;
      }
    }

    refreshStatus();
    const timer = window.setInterval(refreshStatus, isRunning ? 1000 : 10000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [isRunning]);

  async function handleStart(options) {
    setSubmitting(true);
    const toastId = notifyToast(
      "loading",
      "در حال ثبت درخواست " + label + "…",
      { duration: 0 },
    );
    try {
      const next = await collectionOperation("global", "run", options);
      activeRunRef.current = next.started_at || null;
      requestVersion.current += 1;
      setState(next);
      setStartedHere(true);
      setDismissedRun(null);
      setFailuresOpen(false);
      notifyToast(
        "info",
        label + " آغاز شد.",
        { id: toastId, duration: 4500 },
      );
    } catch (error) {
      const message = error.response?.data?.detail
        || "شروع " + label + " ناموفق بود.";
      notifyToast("error", message, { id: toastId, duration: 6500 });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleStop() {
    if (stopping) return;
    setStopping(true);
    try {
      const next = await collectionOperation("global", "stop");
      setState(next);
      notifyToast("info", "درخواست توقف عملیات ثبت شد.");
    } catch (error) {
      notifyToast("error", error.response?.data?.detail || "توقف عملیات ناموفق بود.");
    } finally {
      setStopping(false);
    }
  }

  return (
    <>
      <div className="global-collection-control">
        <CollectionRunButton label={label} onRun={handleStart}
          disabled={!apiOnline} busy={isRunning || submitting}>
          {isRunning || submitting
            ? <LoaderCircle size={17} className="spin" />
            : <RefreshCw size={17} />}
          <span>
            {isRunning
              ? "در حال بروزرسانی " + formatNumber(state.current_source_index) + "/" + formatNumber(state.total_sources)
              : label}
          </span>
        </CollectionRunButton>

        {state?.last_updated_at && <small className="collection-action-card__last-updated">
          {"آخرین اجرای موفق " + new Date(state.last_updated_at).toLocaleString("fa-IR", { timeZone: "Asia/Tehran" })}
        </small>}
        {showStatus && (
          <section
            className={
              "global-collection-control__status"
              + (state.status === "completed_with_errors" ? " global-collection-control__status--warning" : "")
            }
            aria-live="polite"
            aria-label={"وضعیت " + label}
          >
            <div className="global-collection-control__status-heading">
              <div>
                <span className="global-collection-control__eyebrow">
                  {isRunning
                    ? "منبع " + formatNumber(state.current_source_index) + " از " + formatNumber(state.total_sources)
                    : label}
                </span>
                <strong>
                  {isRunning
                    ? state.current_source_label || "در حال آماده‌سازی منبع..."
                    : state.status === "completed_with_errors"
                      ? "بروزرسانی تمام شد؛ بعضی منابع ناموفق بودند"
                      : state.status === "cancelled"
                        ? "عملیات متوقف شد"
                      : state.status === "failed"
                        ? "عملیات ناموفق بود"
                      : "تمام منابع با موفقیت به‌روزرسانی شدند"}
                </strong>
              </div>
              <span className="global-collection-control__percent">{formatNumber(progress)}٪</span>
            </div>

            <div
              className="global-collection-control__track"
              role="progressbar"
              aria-label="پیشرفت عملیات"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={progress}
            >
              <div
                className={
                  "global-collection-control__fill"
                  + (isRunning ? " global-collection-control__fill--active" : "")
                }
                style={{ width: (isRunning && progress === 0 ? 2 : progress) + "%" }}
              />
            </div>

            <p className="global-collection-control__message">
              {isRunning ? (stopping ? "در حال توقف عملیات…" : state.current_message || state.message) : state.message}
            </p>
            <CollectionWait state={state} />
            {!isRunning && duration && (
              <p className="collection-progress__duration">مدت عملیات: <strong>{duration}</strong></p>
            )}
            <p className="global-collection-control__message">
              <strong>{formatNumber((state.records_fetched || 0) +
                (isRunning ? state.current_records_fetched || 0 : 0))}</strong> رکورد دریافت‌شده
            </p>
            {!isRunning && (
              <p className="global-collection-control__message">
                <strong>{formatNumber(state.records_stored || 0)}</strong> آگهی ذخیره یا به‌روزرسانی شد
                {" · "}
                <strong>{formatNumber(state.pages_read || 0)}</strong> صفحه خوانده شد
              </p>
            )}

            <div className="global-collection-control__status-footer">
              <span>
                {formatNumber(state.completed_sources || 0)} از {formatNumber(state.total_sources)} منبع انجام شده
                {" · "}
                {formatNumber(state.successful_sources || 0)} موفق
              </span>
              <div>
                {failedSources.length > 0 && (
                  <button
                    type="button"
                    className="global-collection-control__text-button"
                    onClick={() => setFailuresOpen((current) => !current)}
                    aria-expanded={failuresOpen}
                  >
                    {failuresOpen ? "بستن ناموفق‌ها" : "مشاهده ناموفق‌ها"}
                    {" (" + formatNumber(failedSources.length) + ")"}
                  </button>
                )}
                {isRunning ? (
                  <button
                    type="button"
                    className="global-collection-control__icon-button"
                    onClick={handleStop}
                    disabled={stopping}
                    aria-label="توقف جمع‌آوری سراسری"
                    title={stopping ? "در حال توقف…" : "توقف عملیات"}
                  >
                    {stopping ? <LoaderCircle size={15} className="spin" /> : <X size={15} />}
                  </button>
                ) : (
                  <button
                    type="button"
                    className="global-collection-control__icon-button"
                    onClick={() => {
                      setDismissedRun(runId);
                      setFailuresOpen(false);
                    }}
                    aria-label="بستن وضعیت بروزرسانی"
                    title="بستن"
                  >
                    <X size={15} />
                  </button>
                )}
              </div>
            </div>

            {failuresOpen && failedSources.length > 0 && (
              <div className="global-collection-control__failures">
                <strong><AlertCircle size={15} /> منابع ناموفق</strong>
                <ul>
                  {failedSources.map((failure) => (
                    <li key={failure.key}>
                      <span>{failure.label}</span>
                      <pre>{failure.error}</pre>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {!isRunning && state.status === "completed" && (
              <div className="global-collection-control__success">
                <CheckCircle2 size={15} />
                {formatNumber(state.records_stored || 0)} آگهی اضافه یا به‌روزرسانی شد
                {state.pages_read != null && " · " + formatNumber(state.pages_read) + " صفحه خوانده شد"}
              </div>
            )}
          </section>
        )}
      </div>

    </>
  );
}
