// App content > FAQ (FR-APP-05): the rider app's questions and answers, each in one language
// and category (D-154).
import { EmptyState } from "../../components/states/EmptyState";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { FAQ } from "./articleForm";
import { ArticleList } from "./ArticleList";

export function FaqPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <ArticleList key={region.id} config={FAQ} region={region} />;
}
