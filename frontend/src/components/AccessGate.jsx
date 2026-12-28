import { useTexts } from "../texts.jsx";

/** Solo per un server protetto: il token non finisce nel bundle, in un URL o in localStorage. */
export function AccessGate({ onUnlock, attempted }) {
  const { t } = useTexts();
  function submit(event) {
    event.preventDefault();
    const field = event.currentTarget.elements.namedItem("access");
    const token = field.value;
    field.value = "";
    onUnlock(token);
  }
  return (
    <main className="mx-auto mt-[12vh] max-w-md px-4">
      <form onSubmit={submit} className="card space-y-4 p-6">
        <h1 className="headline text-[22px] font-semibold">{t("access.title")}</h1>
        <p>{t("access.note")}</p>
        {attempted && <p role="alert" className="text-warning">{t("access.rejected")}</p>}
        <label className="block">
          {t("access.label")}
          <input name="access" type="password" autoComplete="off" required className="mt-1 block w-full rounded-control border border-line bg-app p-2 text-strong" />
        </label>
        <button className="rounded-control bg-primary px-4 py-2 text-white" type="submit">{t("access.submit")}</button>
      </form>
    </main>
  );
}
