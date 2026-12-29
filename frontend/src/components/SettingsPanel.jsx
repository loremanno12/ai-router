import { useEffect, useRef } from "react";
import { Image as Picture, X } from "lucide-react";
import { useTexts } from "../texts.jsx";
import { Choice } from "./Choice.jsx";
import { CatalogCredit } from "./Source.jsx";
import { WriterInfo } from "./Writer.jsx";

const LANGUAGES = [
  { value: "it", label: "Italiano" },
  { value: "en", label: "English" },
];

/** Under the gear on a computer, from the bottom of the screen on a phone. */
export function SettingsPanel({ advisor, onClose }) {
  const { t } = useTexts();
  const dialog = useRef(null);

  // The native dialog keeps the focus inside, closes with Esc and gives the focus back to the gear
  useEffect(() => {
    const element = dialog.current;
    if (!element.open) element.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = ""; // leaving the page closes the dialog: close() would call onClose again
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      aria-label={t("settings")}
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && onClose()}
      className="settings flex-col"
    >
      <div className="flex items-center justify-between py-2 pl-5 pr-2.5">
        <h2 className="text-[15px] font-semibold text-strong">{t("settings")}</h2>
        <button
          type="button"
          onClick={onClose}
          aria-label={t("close")}
          className="grid h-11 w-11 place-items-center rounded-full transition-colors sm:h-10 sm:w-10 hover:bg-raised hover:text-strong"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="space-y-6 overflow-y-auto px-5 pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-1">
        <div>
          <Creators
            available={advisor.creators}
            selected={advisor.settings.creators}
            onChange={(creators) => advisor.changeSettings({ creators })}
          />
          {advisor.status?.catalog?.available && !advisor.status.demo && (
            <p className="mt-1 text-[12px] text-muted">{t("source")} <CatalogCredit /></p>
          )}
        </div>
        <WriterInfo writer={advisor.status?.writer} />
        <section>
          <h3 className="mb-2.5 text-[13px] font-medium text-strong">{t("language")}</h3>
          <Choice
            name="lang"
            label={t("language")}
            options={LANGUAGES}
            value={advisor.settings.lang}
            onChange={(lang) => advisor.changeSettings({ lang })}
          />
        </section>
      </div>
    </dialog>
  );
}

function Creators({ available, selected, onChange }) {
  const { t } = useTexts();
  const groups = [
    { creators: available.filter(({ models }) => models > 0) },
    { creators: available.filter(({ models }) => models === 0), title: t("creatorsMediaOnly") },
  ];

  const toggle = (name) =>
    onChange(selected.includes(name) ? selected.filter((item) => item !== name) : [...selected, name]);

  return (
    <section>
      <div className="flex min-h-6 items-center justify-between gap-3">
        <h3 className="text-[13px] font-medium text-strong">{t("creators")}</h3>
        {selected.length > 0 && (
          <button
            type="button"
            onClick={() => onChange([])}
            className="rounded-inner px-1 text-[13px] text-lavender hover:underline"
          >
            {t("creatorsClear")}
          </button>
        )}
      </div>
      <p className="mt-1 text-[13px] text-muted">
        {t(selected.length > 0 ? "creatorsChosen" : available.length > 0 ? "creatorsAll" : "creatorsUnavailable")}
      </p>
      {groups.filter(({ creators }) => creators.length > 0).map(({ creators, title }) => (
        <div key={title ?? "text"} role="group" aria-label={title ?? t("creators")}>
          {title && <h4 className="mt-4 text-[12px] text-muted">{title}</h4>}
          <div className="mt-2.5 flex flex-wrap gap-2">
            {creators.map((creator) => (
              <Creator
                key={creator.name}
                creator={creator}
                isSelected={selected.includes(creator.name)}
                onToggle={() => toggle(creator.name)}
              />
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}

/** The number counts the text models; the icon says that there are pictures and videos too. */
function Creator({ creator: { name, models, media }, isSelected, onToggle }) {
  const { t, formats } = useTexts();
  return (
    <button
      type="button"
      aria-pressed={isSelected}
      onClick={onToggle}
      title={models > 0 && media > 0 ? t("creatorsMediaToo") : undefined}
      className={`flex h-11 items-center gap-2 rounded-control border px-3 text-[13px] transition-colors sm:h-9 ${
        isSelected
          ? "border-primary/60 bg-primary/20 text-strong"
          : "border-line bg-app/60 text-body hover:border-line-strong hover:text-strong"
      }`}
    >
      {name}
      <span className="text-[12px] tabular-nums text-muted">{formats.number(models || media)}</span>
      {models > 0 && media > 0 && <Picture aria-hidden="true" className="h-3.5 w-3.5 text-muted" />}
    </button>
  );
}
