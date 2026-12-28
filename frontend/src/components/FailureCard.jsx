import { TriangleAlert } from "lucide-react";
import { useTexts } from "../texts.jsx";

export function FailureCard({ error, onRetry, className = "p-5" }) {
  const { t } = useTexts();
  return (
    <section className={`card appear ${className}`}>
      <h2 className="flex items-center gap-2 text-[14px] font-medium text-danger">
        <TriangleAlert className="h-4 w-4" />
        {t("failed")}
      </h2>
      <p className="mt-2 leading-relaxed">
        {t(`errors.${error.code}`) ?? error.message ?? t("errors.internal_error")}
      </p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 h-11 rounded-control sm:h-9 border border-line-strong px-3.5 text-[13px] text-strong transition-colors hover:bg-raised"
        >
          {t("retry")}
        </button>
      )}
    </section>
  );
}
