// One scheduled change (FR-ADM-01): its type, file, when it applies and why, who registered
// it, its status (and why it failed), and what it holds: the schedule's week view, or the
// areas it adds and changes on a map. A change still scheduled can be deleted (with
// administration.delete); applied and failed ones stay as history.
import { DeleteOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Descriptions, Drawer, Flex, Typography } from "antd";
import { useMemo, useState } from "react";

import { useScheduledChange, useScheduledChangeWrites } from "../../api/queries";
import type { Region, ScheduledChange } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { StatusChip } from "../../components/list/StatusChip";
import { QueryView } from "../../components/states/QueryView";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { AreaPlan } from "../map/AreaPlan";
import { previewBlocks } from "../operations/schedule";
import { ScheduleWeek } from "../operations/ScheduleWeek";
import { failureText, STATUS_TONES, summaryText } from "./changeText";

interface ChangeDrawerProps {
  open: boolean;
  /** The change shown (kept while the drawer closes). */
  change: ScheduledChange | null;
  region: Region;
  canDelete: boolean;
  onClose: () => void;
}

export function ChangeDrawer({ open, change, region, canDelete, onClose }: ChangeDrawerProps) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const detail = useScheduledChange(region.id, open && change ? change.id : null);
  const writes = useScheduledChangeWrites(region.id);
  const [weekday, setWeekday] = useState(0);

  const remove = () => {
    if (!change) {
      return;
    }
    modal.confirm({
      title: t("admin:changes.deleteTitle"),
      content: t("admin:changes.deleteText"),
      okText: t("admin:changes.delete"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.cancel"),
      onOk: async () => {
        try {
          await writes.remove.mutateAsync(change.id);
          void message.success(t("admin:changes.deleted"));
          onClose();
        } catch (error) {
          void message.error(errorText(error, t));
        }
      },
    });
  };

  return (
    <Drawer
      open={open}
      title={change ? t("admin:changes.title", { file: change.file_name }) : ""}
      width={960}
      onClose={onClose}
      destroyOnHidden
      extra={
        canDelete &&
        change?.status === "scheduled" && (
          <Button danger icon={<DeleteOutlined />} onClick={remove}>
            {t("admin:changes.delete")}
          </Button>
        )
      }
    >
      {change && (
        <Flex vertical gap={16}>
          <Descriptions
            size="small"
            column={{ xs: 1, sm: 2 }}
            items={[
              {
                key: "type",
                label: t("admin:changes.field.type"),
                children: t(`admin:changes.type.${change.change_type}`),
              },
              { key: "file", label: t("admin:changes.field.file"), children: change.file_name },
              {
                key: "apply",
                label: t("admin:changes.field.applyAt"),
                children: formatDateTime(change.apply_at, ctx),
              },
              {
                key: "status",
                label: t("admin:changes.field.status"),
                children: (
                  <Flex vertical gap={2}>
                    <span>
                      <StatusChip tone={STATUS_TONES[change.status]}>
                        {t(`admin:changes.status.${change.status}`)}
                      </StatusChip>{" "}
                      {change.applied_at && formatDateTime(change.applied_at, ctx)}
                    </span>
                    {change.failure && (
                      <Typography.Text type="danger">
                        {failureText(change.failure, t)}
                      </Typography.Text>
                    )}
                  </Flex>
                ),
              },
              {
                key: "summary",
                label: t("admin:changes.field.contents"),
                children: summaryText(change, t),
              },
              {
                key: "reason",
                label: t("admin:changes.field.reason"),
                children: change.reason,
              },
              {
                key: "registered",
                label: t("admin:changes.field.registered"),
                children: `${formatDateTime(change.created_at, ctx)} · ${
                  change.created_by_name ?? EMPTY_VALUE
                }`,
              },
            ]}
          />
          {change.status !== "scheduled" && (
            <Typography.Text type="secondary">{t("admin:changes.historyNote")}</Typography.Text>
          )}
          <QueryView query={detail} isEmpty={() => false}>
            {(data) =>
              data.schedule ? (
                <ScheduleWeek
                  blocks={previewBlocks(data.schedule)}
                  vehicles={uniqueVehicles(data.schedule.blocks)}
                  view="chart"
                  weekday={weekday}
                  onWeekday={setWeekday}
                />
              ) : data.areas ? (
                <AreaPlan items={data.areas} region={region} />
              ) : null
            }
          </QueryView>
        </Flex>
      )}
    </Drawer>
  );
}

/** The vehicles a schedule file names, in name order, for the week view's rows. */
function uniqueVehicles(blocks: { vehicle_id: string; vehicle_name: string }[]) {
  const byId = new Map(blocks.map((block) => [block.vehicle_id, block.vehicle_name]));
  return [...byId.entries()]
    .map(([id, name]) => ({ id, name }))
    .sort((a, b) => a.name.localeCompare(b.name));
}
