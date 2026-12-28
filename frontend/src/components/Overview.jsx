import { FailureCard } from "./FailureCard.jsx";
import { SetupCard } from "./ModelCard.jsx";
import { ModelMap } from "./ModelMap.jsx";

/** Beside the box, before the first question: every model at a glance. Only on wide screens. */
export function Overview({ advisor }) {
  const { status, overview, settings } = advisor;
  const error = status?.down ? status.code : status?.catalog?.error_code;

  if (overview) {
    const isAllowed = ({ creator }) => !settings.creators.length || settings.creators.includes(creator);
    return (
      <ModelMap
        models={overview.models.filter(isAllowed)}
        source={overview.source}
        className="hidden flex-1 xl:flex xl:p-6"
      />
    );
  }
  if (error === "missing_api_key") {
    return (
      <div className="hidden flex-1 place-items-center xl:grid">
        <SetupCard className="max-w-xl p-7" />
      </div>
    );
  }
  if (error) {
    return (
      <div className="hidden flex-1 place-items-center xl:grid">
        <FailureCard error={{ code: error }} className="max-w-xl p-7" />
      </div>
    );
  }
  return <div aria-hidden="true" className="card hidden flex-1 animate-pulse xl:block" />;
}
