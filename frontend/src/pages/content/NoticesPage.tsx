// App content > Notices (FR-APP-03): the rider app's notices, each in one language (D-149).
import { EmptyState } from "../../components/states/EmptyState";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { NOTICES } from "./articleForm";
import { ArticleList } from "./ArticleList";

export function NoticesPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <ArticleList key={region.id} config={NOTICES} region={region} />;
}
