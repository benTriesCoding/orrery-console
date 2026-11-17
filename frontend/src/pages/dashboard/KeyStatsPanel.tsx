// The Key stats panel (FR-DASH-05): calls completed, calls, average wait and distance for
// today, this week or this month in the region's calendar (GET /stats/kpis). Today also
// refreshes from the live connection's kpi_tick, every 30 s, without asking the server.
// The panel can be folded away like the other dashboard panels.
import { Col, Collapse, Row, Statistic, Tabs } from "antd";
import { useState } from "react";

import { useKpis } from "../../api/queries";
import type { KpiSet, PeriodName, Region } from "../../api/types";
import { QueryView } from "../../components/states/QueryView";
import { formatDistance, formatDuration, formatNumber } from "../../format";
import { useT } from "../../i18n/useT";
import { useLive } from "../../live/liveContext";
import { useFormatContext } from "../../region/regionContext";

const PERIODS: readonly PeriodName[] = ["today", "week", "month"];

function KpiFigures({ kpis }: { kpis: KpiSet }) {
  const { t } = useT();
  const ctx = useFormatContext();
  if (!ctx) {
    return null;
  }
  const figures = [
    { key: "completed", value: formatNumber(kpis.completed_trips, ctx) },
    { key: "calls", value: formatNumber(kpis.calls, ctx) },
    { key: "avgWait", value: formatDuration(kpis.avg_wait_s, ctx) },
    { key: "distance", value: formatDistance(kpis.distance_m, ctx, 0) },
  ] as const;
  return (
    <Row gutter={[12, 12]}>
      {figures.map((figure) => (
        <Col span={12} key={figure.key}>
          <Statistic
            title={t(`dashboard:stats.${figure.key}`)}
            value={figure.value}
            valueStyle={{ fontSize: 20 }}
          />
        </Col>
      ))}
    </Row>
  );
}

function PeriodKpis({ region, period }: { region: Region; period: PeriodName }) {
  const query = useKpis(region.id, period);
  const { data } = useLive();
  const liveToday = period === "today" ? data?.kpis : null;

  if (liveToday) {
    return <KpiFigures kpis={liveToday} />;
  }
  return (
    <QueryView query={query} isEmpty={() => false}>
      {(kpis) => <KpiFigures kpis={kpis} />}
    </QueryView>
  );
}

export function KeyStatsPanel({ region }: { region: Region }) {
  const { t } = useT();
  const [period, setPeriod] = useState<PeriodName>("today");

  return (
    <Collapse
      size="small"
      defaultActiveKey={["stats"]}
      items={[
        {
          key: "stats",
          label: t("dashboard:stats.title"),
          children: (
            <Tabs
              size="small"
              tabBarGutter={12} // room for longer period names (NFR-I18N-10)
              activeKey={period}
              onChange={(key) => setPeriod(key as PeriodName)}
              destroyOnHidden
              items={PERIODS.map((key) => ({
                key,
                label: t(`dashboard:stats.${key}`),
                children: <PeriodKpis region={region} period={key} />,
              }))}
            />
          ),
        },
      ]}
    />
  );
}
