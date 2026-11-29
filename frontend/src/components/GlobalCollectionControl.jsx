import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, LoaderCircle, RefreshCw, X } from "lucide-react";
import {
  collectionOperation,
  getGlobalCollectionStatus,
  startGlobalCollection,
} from "../services/api";
import { notifyToast } from "../utils/toast";
import CollectionWait from "./CollectionWait";
import "./GlobalCollectionControl.css";

function formatNumber(value) {
  if (value === null || value === undefined || value === "") return "—";
  return new Intl.NumberFormat("fa-IR").format(value);
}

export default function GlobalCollectionControl({ apiOnline, fullScan = false }) {
  const label = fullScan ? "اسکن کامل ستاد" : "به‌روزرسانی سراسری";
  const [state, setState] = useState(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [failuresOpen, setFailuresOpen] = useState(false);
  const [dismissedRun, setDismissedRun] = useState(null);
  const [startedHere, setStartedHere] = useState(false);
  const requestVersion = useRef(0);

  const isRunning = state?.status === "running";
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
        const next = fullScan ? await collectionOperation("full", "status") : await getGlobalCollectionStatus();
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
  }, [fullScan, isRunning]);

  useEffect(() => {
    if (!confirmOpen) return undefined;
    function closeOnEscape(event) {
      if (event.key === "Escape" && !submitting) setConfirmOpen(false);
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [confirmOpen, submitting]);

  async function handleStart() {
    setSubmitting(true);
    const toastId = notifyToast(
      "loading",
      "در حال ثبت درخواست " + label + "…",
      { duration: 0 },
    );
    try {
      const next = fullScan ? await collectionOperation("full", "run", true) : await startGlobalCollection();
      requestVersion.current += 1;
      setState(next);
      setStartedHere(true);
      setDismissedRun(null);
      setFailuresOpen(false);
      setConfirmOpen(false);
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
      const next = await collectionOperation(fullScan ? "full" : "global", "stop");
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
      <div className={"global-collection-control" + (fullScan ? " global-collection-control--settings" : "")}>
        <button
          type="button"
          className="global-collection-control__button"
          onClick={() => fullScan ? setConfirmOpen(true) : handleStart()}
          disabled={!apiOnline || isRunning || submitting}
          title={
            !apiOnline
              ? "ارتباط با سرور برقرار نیست"
              : isRunning
                ? label + " در حال اجراست"
                : label
          }
          aria-label={label}
        >
          {isRunning || submitting
            ? <LoaderCircle size={17} className="spin" />
            : <RefreshCw size={17} />}
          <span>
            {isRunning
              ? "در حال بروزرسانی " + formatNumber(state.current_source_index) + "/" + formatNumber(state.total_sources)
              : label}
          </span>
        </button>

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
            {state.page_limit_per_source && <p className="global-collection-control__message">
              تا {formatNumber(state.page_limit_per_source)} صفحهٔ اول از هر منبع بررسی می‌شود.
            </p>}
            <CollectionWait state={state} />
            <p className="global-collection-control__message">
              {formatNumber((state.records_fetched || 0) +
                (isRunning ? state.current_records_fetched || 0 : 0))} رکورد دریافت‌شده
              {" · "}
              {formatNumber((state.records_processed || 0) +
                (isRunning ? state.current_records_processed || 0 : 0))} رکورد پردازش‌شده
            </p>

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
                {formatNumber(state.successful_sources)} منبع با موفقیت به‌روزرسانی شد.
              </div>
            )}
          </section>
        )}
      </div>

      {confirmOpen && (
        <div
          className="global-collection-dialog-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !submitting) setConfirmOpen(false);
          }}
        >
          <section
            className="global-collection-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="global-collection-dialog-title"
            aria-describedby="global-collection-dialog-description"
          >
            <div className="global-collection-dialog__heading">
              <span><RefreshCw size={19} /></span>
              <button
                type="button"
                className="global-collection-control__icon-button"
                onClick={() => !submitting && setConfirmOpen(false)}
                aria-label="بستن پنجره تایید"
                disabled={submitting}
              >
                <X size={17} />
              </button>
            </div>
            <h2 id="global-collection-dialog-title">اسکن کامل ستاد شروع شود؟</h2>
            <p id="global-collection-dialog-description">
              تمام صفحات قابل دریافت منابع فعلی ستاد از ابتدا بررسی می‌شوند.
              این عملیات می‌تواند زمان‌بر باشد.
            </p>
            <div className="global-collection-dialog__actions">
              <button
                type="button"
                className="global-collection-dialog__cancel"
                onClick={() => setConfirmOpen(false)}
                disabled={submitting}
              >
                انصراف
              </button>
              <button
                type="button"
                className="global-collection-dialog__confirm"
                onClick={handleStart}
                disabled={submitting || !apiOnline}
              >
                {submitting
                  ? <LoaderCircle size={16} className="spin" />
                  : <RefreshCw size={16} />}
                شروع اسکن کامل
              </button>
            </div>
          </section>
        </div>
      )}
    </>
  );
}
