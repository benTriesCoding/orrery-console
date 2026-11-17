// App content > Home content (FR-APP-01, FR-LIST-09): the rider app's top banners and spot
// bubbles, one tab each (?tab=banners | spot_bubbles; D-153). Each tab is an ordered content
// list (OrderedContentList) with its own filters, order and Publish.
import { Flex, Tabs } from "antd";
import { useSearchParams } from "react-router";

import type { Region } from "../../api/types";
import { EmptyState } from "../../components/states/EmptyState";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { OrderedContentList } from "./OrderedContentList";
import { BANNERS, HOME_KINDS } from "./orderedContent";

const DEFAULT_TAB = BANNERS;

function HomeContent({ region }: { region: Region }) {
  const { t } = useT();
  const [params, setParams] = useSearchParams();
  const config = HOME_KINDS.find((kind) => kind.tab === params.get("tab")) ?? DEFAULT_TAB;
  // A new tab, and Reset, start the tab's list from scratch (only the tab stays in the URL).
  const showTab = (tab: string) =>
    setParams(tab === DEFAULT_TAB.tab ? new URLSearchParams() : new URLSearchParams({ tab }));

  return (
    <Flex vertical gap={0}>
      <Tabs
        activeKey={config.tab}
        onChange={showTab}
        items={HOME_KINDS.map((kind) => ({
          key: kind.tab,
          label: t(`content:ordered.listName.${kind.kind}`),
        }))}
      />
      <OrderedContentList
        key={config.kind}
        config={config}
        region={region}
        onReset={() => showTab(config.tab)}
      />
    </Flex>
  );
}

export function HomeContentPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <HomeContent key={region.id} region={region} />;
}
