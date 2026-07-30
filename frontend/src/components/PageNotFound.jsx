import { useLocation, useNavigate } from "react-router-dom";
import { Button } from "@/components/Button";
import { I18nProvider, useTranslation } from "@/i18n";

function NotFoundContent() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { t } = useTranslation();

  return (
    <div className="flex min-h-screen items-center justify-center bg-app">
      <div className="space-y-6 text-center">
        <h1 className="text-8xl font-light text-muted-text">404</h1>
        <div className="space-y-2">
          <p className="text-primary-text">
            {t("notFoundTitle")}{" "}
            <span className="font-medium text-primary">"{pathname}"</span>
          </p>
          <p className="text-sm text-secondary-text">{t("notFoundDesc")}</p>
        </div>
        <Button onClick={() => navigate("/")}>
          {t("goHome")}
        </Button>
      </div>
    </div>
  );
}

export default function PageNotFound() {
  return (
    <I18nProvider lang="it" setLang={() => {}}>
      <NotFoundContent />
    </I18nProvider>
  );
}
