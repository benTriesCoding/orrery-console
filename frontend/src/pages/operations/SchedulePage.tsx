// Operations > Schedule (FR-OPS-01..03): an operator's weekly timetable, read-only in M1.
// Filters: operator (operator accounts: their own), version (by its effective date; by default
// the one in effect today) and view (chart or table). The header shows the version's effective
// date, source file, registration and status. Weekday tabs (Monday-Sunday; today's weekday
// first) show one row per vehicle over 05:00-25:00 with blocks coloured by kind and a legend,
// or the same blocks as a table. The settings live in the URL, so a view can be bookmarked.
//
// FR-OPS-04 (Phase 11.4): "Upload schedule" (operations.edit, administration.create and a
// provider that can write schedules) checks a filled-in template and registers it as a
// scheduled change for the chosen operator (UploadScheduleDrawer).
import { UploadOutlined } from "@ant-design/icons";
import { Button, Card, Descriptions, Flex, Form, Segmented, Select } from "antd";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";

import {
  useMetaConfig,
  useOperators,
  useSchedule,
  useScheduleVersions,
  useVehicles,
} from "../../api/queries";
import type { Region, Schedule } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { type ChipTone, StatusChip } from "../../components/list/StatusChip";
import { EmptyState } from "../../components/states/EmptyState";
import { ErrorState } from "../../components/states/ErrorState";
import { LoadingState } from "../../components/states/LoadingState";
import { QueryView } from "../../components/states/QueryView";
import {
  type FormatContext,
  formatContextFor,
  formatDateTime,
  formatLocalDate,
  regionToday,
} from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import {
  readScheduleSettings,
  SCHEDULE_VIEWS,
  type ScheduleSettings,
  scheduleSearch,
  type ScheduleView,
  versionInEffect,
  weekdayOf,
} from "./schedule";
import { ScheduleWeek } from "./ScheduleWeek";
import { UploadScheduleDrawer } from "./UploadScheduleDrawer";

/** Enough for every vehicle of a region (the API's largest page), for the chart's rows. */
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;
const STATUS_TONES: Record<Schedule["status"], ChipTone> = {
  active: "positive",
  superseded: "neutral",
  draft: "caution",
};

/** The version's header (FR-OPS-02): effective date, source file, registration, status. */
function ScheduleHeader({ schedule, ctx }: { schedule: Schedule; ctx: FormatContext }) {
  const { t } = useT();
  return (
    <Descriptions
      size="small"
      column={{ xs: 1, sm: 2, lg: 4 }}
      items={[
        {
          key: "effective",
          label: t("operations:schedule.header.effectiveFrom"),
          children: formatLocalDate(schedule.effective_from, ctx),
        },
        {
          key: "file",
          label: t("operations:schedule.header.sourceFile"),
          children: schedule.source_file_name ?? t("operations:schedule.noFile"),
        },
        {
          key: "registered",
          label: t("operations:schedule.header.registeredAt"),
          children: formatDateTime(schedule.registered_at, ctx, { style: "date" }),
        },
        {
          key: "status",
          label: t("operations:schedule.header.status"),
          children: (
            <StatusChip tone={STATUS_TONES[schedule.status]}>
              {t(`operations:schedule.status.${schedule.status}`)}
            </StatusChip>
          ),
        },
      ]}
    />
  );
}

function ScheduleContent({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const [uploading, setUploading] = useState(false);
  const [params, setParams] = useSearchParams();
  const settings = useMemo(() => readScheduleSettings(params), [params]);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const today = regionToday(region.timezone);

  const operators = useOperators(region.id);
  const vehicles = useVehicles(region.id, ALL_VEHICLES);
  const operatorList = operators.data?.items ?? [];
  // By default: an operator account's own operator, else the first one of the region.
  const operatorId = settings.operatorId ?? user.affiliation_operator_id ?? operatorList[0]?.id;
  const versions = useScheduleVersions(region.id, operatorId);
  const versionList = versions.data ?? [];
  const inEffect = versionInEffect(versionList, today);
  const version = versionList.find((item) => item.id === settings.versionId) ?? inEffect;
  const schedule = useSchedule(
    region.id,
    operatorId && version ? { operatorId, on: version.effective_from } : null,
  );
  const weekday = settings.weekday ?? weekdayOf(today);
  const operatorVehicles = (vehicles.data?.items ?? [])
    .filter((vehicle) => vehicle.operator_id === operatorId)
    .map((vehicle) => ({ id: vehicle.id, name: vehicle.display_name }));

  const canUpload =
    (meta.data?.provider.capabilities.write_schedules ?? false) &&
    user.permissions.includes("operations.edit") &&
    user.permissions.includes("administration.create");
  const operatorName = operatorList.find((operator) => operator.id === operatorId)?.name ?? "";

  const change = (changes: Partial<ScheduleSettings>) =>
    setParams(scheduleSearch({ ...settings, ...changes }));

  let content;
  if (operators.isPending || (operatorId && versions.isPending)) {
    content = <LoadingState />;
  } else if (operators.isError) {
    content = <ErrorState error={operators.error} onRetry={() => void operators.refetch()} />;
  } else if (!operatorId) {
    content = <EmptyState description={t("operations:schedule.noOperator")} />;
  } else if (versions.isError) {
    content = <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />;
  } else if (!version) {
    content = <EmptyState description={t("operations:schedule.noSchedule")} />;
  } else {
    content = (
      <QueryView query={schedule} isEmpty={() => false}>
        {(data) => (
          <Flex vertical gap={8}>
            <ScheduleHeader schedule={data} ctx={ctx} />
            <ScheduleWeek
              blocks={data.blocks ?? []}
              vehicles={operatorVehicles}
              view={settings.view}
              weekday={weekday}
              onWeekday={(day) => change({ weekday: day })}
            />
          </Flex>
        )}
      </QueryView>
    );
  }

  return (
    <Flex vertical gap={16}>
      <Card size="small">
        <Flex justify="space-between" align="flex-start" gap={12} wrap>
          <Form layout="inline" style={{ rowGap: 12 }}>
            <Form.Item label={t("operations:schedule.field.operator")}>
              <Select
                style={{ width: 200 }}
                aria-label={t("operations:schedule.field.operator")}
                value={operatorId}
                options={operatorList.map((operator) => ({
                  value: operator.id,
                  label: operator.name,
                }))}
                // Another operator has other versions: show the one in effect today.
                onChange={(value: string) => change({ operatorId: value, versionId: undefined })}
              />
            </Form.Item>
            <Form.Item label={t("operations:schedule.field.version")}>
              <Select
                style={{ width: 240 }}
                aria-label={t("operations:schedule.field.version")}
                value={version?.id}
                disabled={versionList.length === 0}
                options={versionList.map((item) => ({
                  value: item.id,
                  label:
                    item.id === inEffect?.id
                      ? `${formatLocalDate(item.effective_from, ctx)} · ${t("operations:schedule.current")}`
                      : formatLocalDate(item.effective_from, ctx),
                }))}
                onChange={(value: string) => change({ versionId: value })}
              />
            </Form.Item>
            <Form.Item label={t("operations:schedule.field.view")} style={{ marginInlineEnd: 0 }}>
              <Segmented<ScheduleView>
                aria-label={t("operations:schedule.field.view")}
                value={settings.view}
                options={SCHEDULE_VIEWS.map((view) => ({
                  value: view,
                  label: t(`operations:schedule.view.${view}`),
                }))}
                onChange={(view) => change({ view })}
              />
            </Form.Item>
          </Form>
          {canUpload && operatorId && (
            <Button icon={<UploadOutlined />} onClick={() => setUploading(true)}>
              {t("operations:upload.button")}
            </Button>
          )}
        </Flex>
      </Card>
      <Card size="small">{content}</Card>
      {canUpload && operatorId && (
        <UploadScheduleDrawer
          open={uploading}
          region={region}
          operatorId={operatorId}
          operatorName={operatorName}
          vehicles={operatorVehicles}
          view={settings.view}
          onClose={() => setUploading(false)}
        />
      )}
    </Flex>
  );
}

export function SchedulePage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <ScheduleContent key={region.id} region={region} />;
}
