import { useState } from "react";
import { Settings as Gear } from "lucide-react";
import { useTexts } from "../texts.jsx";
import { SettingsPanel } from "./SettingsPanel.jsx";
import { CatalogCredit } from "./Source.jsx";

const DOTS = { ok: "bg-ok", warning: "bg-warning", danger: "bg-danger", quiet: "bg-muted animate-pulse" };

/** What the state of the program means for the user, from the worst case to the normal one. */
function describe(status) {
  if (!status) return ["quiet", "loading"];
  if (status.down) return ["danger", "down"];
  const { catalog, demo, model } = status;
  if (model === "error") return ["danger", "error"];
  if (!catalog.available) {
    if (catalog.error_code === "missing_api_key") return ["warning", "missingKey"];
    return catalog.error_code ? ["danger", "error"] : ["quiet", "starting"];
  }
  if (demo) return ["warning", "demo"];
  return catalog.stale ? ["warning", "stale"] : ["ok", "ready"];
}

function StatusPill({ status }) {
  const { t } = useTexts();
  const [tone, key] = describe(status);
  return (
    <div className="flex flex-col items-end gap-0.5 whitespace-nowrap px-1 text-[12px] leading-tight text-body">
      <span className="flex items-center gap-2">
        <span className={`h-1.5 w-1.5 rounded-full ${DOTS[tone]}`} />
        {t(`status.${key}`, { count: status?.catalog?.models })}
      </span>
      {status?.catalog?.available && !status.demo && (
        <span className="text-muted"><CatalogCredit /></span>
      )}
    </div>
  );
}

export function Header({ advisor }) {
  const { t } = useTexts();
  const [isOpen, setIsOpen] = useState(false);
  const hasFilter = advisor.settings.creators.length > 0;

  return (
    <header className="mx-auto flex h-16 w-full max-w-4xl shrink-0 items-center gap-3 px-4 sm:px-6 xl:h-[4.5rem] xl:max-w-[120rem] xl:px-8">
      <h1 className="wordmark mr-auto text-[19px] font-semibold tracking-tight xl:text-[21px]">AI Router</h1>
      <StatusPill status={advisor.status} />
      <button
        type="button"
        onClick={() => setIsOpen(true)}
        aria-label={t("settings")}
        aria-haspopup="dialog"
        title={t("settings")}
        className="group relative grid h-11 w-11 place-items-center rounded-full sm:h-10 sm:w-10 border border-line bg-surface text-body transition-colors hover:border-line-strong hover:bg-raised hover:text-strong"
      >
        <Gear className="h-[18px] w-[18px] transition-transform duration-300 group-hover:rotate-45" strokeWidth={1.75} />
        {hasFilter && (
          <span className="absolute right-0 top-0 h-2.5 w-2.5 rounded-full border-2 border-app bg-primary" />
        )}
      </button>
      {isOpen && <SettingsPanel advisor={advisor} onClose={() => setIsOpen(false)} />}
    </header>
  );
}
