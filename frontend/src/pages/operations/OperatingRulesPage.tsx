// Operations > Operating rules (FR-OPS-15): one row per operator of the region with its
// maximum wait, maximum detour and arrival notice (time and distance), and when and by whom
// they were last changed. Selecting a row opens the drawer; administrators (operations.edit,
// requirements 15 Q-5 default) can change the rules there if the provider can store them
// (capability write_operating_rules). Operator accounts see only their own operator.
// A change applies to new calls and to calls still waiting for a vehicle (D-120).
import { Card, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { useMetaConfig, useOperatingRules } from "../../api/queries";
import type { OperatorRules, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { EmptyState } from "../../components/states/EmptyState";
import { QueryView } from "../../components/states/QueryView";
import { formatContextFor, formatDuration, formatNumber, formatShortDistance } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { LastModified } from "./LastModified";
import { RulesDrawer } from "./RulesDrawer";

interface DrawerState {
  open: boolean;
  rules: OperatorRules | null;
}

function OperatingRules({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const rules = useOperatingRules(region.id);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, rules: null });

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const writable = meta.data?.provider.capabilities.write_operating_rules ?? false;
  const canEdit = writable && user.permissions.includes("operations.edit");
  const open = (row: OperatorRules) => setDrawer({ open: true, rules: row });

  const columns: ColumnsType<OperatorRules> = [
    { key: "operator", title: t("operations:rules.field.operator"), dataIndex: "operator_name" },
    {
      key: "max_wait",
      title: t("operations:rules.field.max_wait_min"),
      align: "right",
      render: (_value, row) => formatDuration(row.max_wait_s, ctx),
    },
    {
      key: "max_detour",
      title: t("operations:rules.field.max_detour_pct"),
      align: "right",
      render: (_value, row) => `${formatNumber(row.max_detour_pct, ctx)} %`,
    },
    {
      key: "notice_time",
      title: t("operations:rules.field.notice_min"),
      align: "right",
      render: (_value, row) => formatDuration(row.arrival_notice_s, ctx),
    },
    {
      key: "notice_distance",
      title: t("operations:rules.field.notice_distance"),
      align: "right",
      render: (_value, row) => formatShortDistance(row.arrival_notice_m, ctx),
    },
    {
      key: "last_modified",
      title: t("operations:rules.field.lastModified"),
      render: (_value, row) => <LastModified rules={row} ctx={ctx} />,
    },
  ];

  return (
    <Card size="small">
      <Typography.Paragraph type="secondary">{t("operations:rules.note")}</Typography.Paragraph>
      <QueryView query={rules}>
        {(rows) => (
          <Table<OperatorRules>
            aria-label={t("shell:page.operatingRules")}
            rowKey="operator_id"
            size="middle"
            columns={columns}
            dataSource={rows}
            pagination={false}
            scroll={{ x: "max-content" }}
            onRow={(row) => ({
              onClick: () => open(row),
              onKeyDown: (event) => {
                if (event.key === "Enter") {
                  open(row);
                }
              },
              tabIndex: 0,
              style: { cursor: "pointer" },
            })}
          />
        )}
      </QueryView>
      <RulesDrawer
        open={drawer.open}
        rules={drawer.rules}
        region={region}
        canEdit={canEdit}
        onClose={() => setDrawer((current) => ({ ...current, open: false }))}
      />
    </Card>
  );
}

export function OperatingRulesPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <OperatingRules key={region.id} region={region} />;
}
