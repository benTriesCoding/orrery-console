// App content > Popups (FR-APP-02): the rider app's popups, an ordered content list like a
// Home content tab, plus each popup's type (an image, or a rich-text body; D-154).
import { useSearchParams } from "react-router";

import type { Region } from "../../api/types";
import { EmptyState } from "../../components/states/EmptyState";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { OrderedContentList } from "./OrderedContentList";
import { POPUPS } from "./orderedContent";

function Popups({ region }: { region: Region }) {
  const [, setParams] = useSearchParams();
  return (
    <OrderedContentList
      config={POPUPS}
      region={region}
      onReset={() => setParams(new URLSearchParams())}
    />
  );
}

export function PopupsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Popups key={region.id} region={region} />;
}
