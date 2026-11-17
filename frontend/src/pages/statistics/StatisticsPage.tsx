// Statistics (FR-STAT-01..03): the KPIs of requirements 6.3 for a period chosen with a date range or
// the presets Today / 1 week / 1 month / 3 months (the last 7 days by default), as cards in
// three groups. Each card shows how it is calculated on hover or keyboard focus. Export to
// Excel needs statistics.export. Below the cards, four charts (FR-STAT-04, StatisticsCharts).
// Administrators and region officials can narrow everything, export included, to one operator
// (FR-STAT-05); operator accounts always see their own fleet (the server applies the scope).
// The period and the operator live in the URL (?date_from=&date_to=&operator_id=).
import { Flex, theme, Typography } from "antd";
import { lazy, Suspense, useMemo } from "react";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useKpiRange, useOperators, useStatsCharts } from "../../api/queries";
import type { KpiSet, Region, StatsFilter } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { StatCard } from "../../components/StatCard";
import { presetRange } from "../../components/list/datePresets";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { LoadingState } from "../../components/states/LoadingState";
import { QueryView } from "../../components/states/QueryView";
import {
  type FormatContext,
  formatContextFor,
  formatLocalDate,
  regionToday,
  timeZoneLabel,
} from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { KPI_CARDS, KPI_GROUPS, type KpiGroup } from "./kpiCards";

/** The charts and their library load only when this page is opened (D-141). */
const StatisticsCharts = lazy(() =>
  import("./StatisticsCharts").then((module) => ({ default: module.StatisticsCharts })),
);

/** Besides the period, the page filters by operator (FR-STAT-05). */
const FILTER_KEYS: readonly string[] = ["operator_id"];

/** Accent colours of the three groups (the first is the brand colour). */
const SERVICE_ACCENT = "#3B6EA8";
const EFFICIENCY_ACCENT = "#7A5AB8";

function KpiGroups({ kpis, ctx }: { kpis: KpiSet; ctx: FormatContext }) {
  const { t } = useT();
  const { token } = theme.useToken();
  const accents: Record<KpiGroup, string> = {
    demand: token.colorPrimary,
    service: SERVICE_ACCENT,
    efficiency: EFFICIENCY_ACCENT,
  };

  return (
    <Flex vertical gap={20}>
      {KPI_GROUPS.map((group) => (
        <section key={group} aria-label={t(`statistics:group.${group}`)}>
          <Typography.Title level={5} style={{ marginTop: 0 }}>
            {t(`statistics:group.${group}`)}
          </Typography.Title>
          {/* Each group fills one row on a desktop screen; narrow windows wrap the cards. */}
          <Flex wrap gap={12}>
            {KPI_CARDS.filter((card) => card.group === group).map((card) => (
              <div key={card.key} style={{ flex: "1 1 180px", minWidth: 0 }}>
                <StatCard
                  label={t(`statistics:kpi.${card.key}.label`)}
                  value={card.value(kpis, ctx)}
                  note={card.note ? t(`statistics:unit.${card.note}`) : undefined}
                  definition={t(`statistics:kpi.${card.key}.definition`)}
                  accent={accents[group]}
                />
              </div>
            ))}
          </Flex>
        </section>
      ))}
    </Flex>
  );
}

function Statistics({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const options = useMemo<ListOptions>(
    () => ({
      filterKeys: FILTER_KEYS,
      defaultDates: () => presetRange("week", regionToday(region.timezone)),
    }),
    [region.timezone],
  );
  const list = useListState(options);
  // defaultDates always gives a period, so both dates are set.
  const operatorId = list.state.filters.operator_id;
  const filter: StatsFilter = {
    date_from: list.state.dateFrom ?? "",
    date_to: list.state.dateTo ?? "",
    ...(operatorId ? { operator_id: operatorId } : {}),
  };
  const kpis = useKpiRange(region.id, filter);
  const charts = useStatsCharts(region.id, filter);
  // Operator accounts see their own fleet only: no operator choice for them.
  const chooseOperator = user.role !== "operator";
  const operators = useOperators(chooseOperator ? region.id : undefined);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);

  const exportKpis = () =>
    downloadFile(
      api.GET("/api/v1/stats/kpis/export", {
        params: { query: { ...filter, region_id: region.id } },
        parseAs: "blob",
      }),
    );

  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={list.reset}
          period={{ timeZone: region.timezone }}
          selects={
            chooseOperator
              ? [
                  {
                    name: "operator_id",
                    label: t("statistics:filter.operator"),
                    options: (operators.data?.items ?? []).map((operator) => ({
                      value: operator.id,
                      label: operator.name,
                    })),
                    width: 200,
                  },
                ]
              : []
          }
        />
      }
      tabs={
        <Flex vertical gap={2}>
          <Typography.Text strong>
            {t("statistics:period", {
              from: formatLocalDate(filter.date_from, ctx),
              to: formatLocalDate(filter.date_to, ctx),
              zone: timeZoneLabel(ctx),
            })}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {user.role === "operator" ? t("statistics:ownFleet") : t("statistics:definitionHint")}
          </Typography.Text>
        </Flex>
      }
      actions={
        user.permissions.includes("statistics.export") ? (
          <ExportButton onExport={exportKpis} />
        ) : undefined
      }
    >
      <Flex vertical gap={24}>
        <QueryView query={kpis} isEmpty={() => false}>
          {(data) => <KpiGroups kpis={data} ctx={ctx} />}
        </QueryView>
        <QueryView query={charts} isEmpty={() => false}>
          {(data) => (
            <Suspense fallback={<LoadingState />}>
              <StatisticsCharts charts={data} ctx={ctx} />
            </Suspense>
          )}
        </QueryView>
      </Flex>
    </ListPage>
  );
}

export function StatisticsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Statistics key={region.id} region={region} />;
}
