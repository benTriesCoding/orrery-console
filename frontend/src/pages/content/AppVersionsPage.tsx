// App content > App versions (FR-APP-04): the current version of each app and platform at the
// top (with the minimum required code in force), then every registered version with filters
// (app, platform, version name), the requirements document columns, and Register (app_content.create). A row
// opens the version read-only: versions are never edited (D-156). No export (requirements 8.1).
import { PlusOutlined } from "@ant-design/icons";
import { Button, Card, Flex, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { useAppVersions, useCurrentAppVersions } from "../../api/queries";
import type { AppVersion, AppVersionListQuery, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime, formatNumber } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { AppVersionDrawer } from "./AppVersionDrawer";
import { APP_KINDS, APP_PLATFORMS } from "./appVersionForm";

const LIST_OPTIONS: ListOptions = { filterKeys: ["app", "platform"] };

interface DrawerState {
  open: boolean;
  version: AppVersion | null;
}

function CurrentVersions({ current, region }: { current: AppVersion[]; region: Region }) {
  const { t, i18n } = useT();
  const ctx = formatContextFor(region, i18n.language);
  return (
    <Card size="small" title={t("content:version.current")}>
      {current.length === 0 ? (
        <Typography.Text type="secondary">{t("content:version.noCurrent")}</Typography.Text>
      ) : (
        <Flex gap={24} wrap>
          {current.map((version) => (
            <Flex key={version.id} vertical gap={2} style={{ minWidth: 180 }}>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {`${t(`content:version.app.${version.app}`)} · ${t(`content:version.platform.${version.platform}`)}`}
              </Typography.Text>
              <Typography.Text strong>
                {t("content:version.currentItem", {
                  name: version.version_name,
                  code: version.version_code,
                })}
              </Typography.Text>
              <Typography.Text style={{ fontSize: 12 }}>
                {t("content:version.currentMinimum", { code: version.min_required_code })}
              </Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {formatDateTime(version.released_at, ctx, { style: "date" })}
              </Typography.Text>
            </Flex>
          ))}
        </Flex>
      )}
    </Card>
  );
}

function Versions({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as AppVersionListQuery;
  const versions = useAppVersions(region.id, query);
  const current = useCurrentAppVersions(region.id).data ?? [];
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, version: null });
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);

  const columns: ColumnsType<AppVersion> = [
    {
      key: "app",
      title: t("content:version.field.app"),
      width: 100,
      render: (_value, version) => t(`content:version.app.${version.app}`),
    },
    {
      key: "platform",
      title: t("content:version.field.platform"),
      width: 90,
      render: (_value, version) => t(`content:version.platform.${version.platform}`),
    },
    {
      key: "version_name",
      title: t("content:version.field.name"),
      dataIndex: "version_name",
      width: 100,
    },
    {
      key: "version_code",
      title: t("content:version.field.code"),
      align: "right",
      width: 100,
      sorter: true,
      render: (_value, version) => formatNumber(version.version_code, ctx),
    },
    {
      key: "min_required_code",
      title: t("content:version.field.minimum"),
      align: "right",
      width: 130,
      render: (_value, version) => formatNumber(version.min_required_code, ctx),
    },
    {
      key: "download_url",
      title: t("content:version.field.download"),
      width: 220,
      ellipsis: true,
      render: (_value, version) => (
        <a
          href={version.download_url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(event) => event.stopPropagation()}
        >
          {version.download_url}
        </a>
      ),
    },
    {
      key: "released_at",
      title: t("content:version.field.uploaded"),
      width: 160,
      sorter: true,
      render: (_value, version) => formatDateTime(version.released_at, ctx),
    },
    {
      key: "release_notes",
      title: t("content:version.field.notes"),
      width: 180,
      ellipsis: { showTitle: false },
      render: (_value, version) =>
        version.release_notes ? (
          <Tooltip title={<span style={{ whiteSpace: "pre-wrap" }}>{version.release_notes}</span>}>
            {version.release_notes.split("\n")[0]}
          </Tooltip>
        ) : (
          EMPTY_VALUE
        ),
    },
  ];

  return (
    <Flex vertical gap={16}>
      <CurrentVersions current={current} region={region} />
      <ListPage
        filters={
          <FilterBar
            state={list.state}
            onSearch={list.search}
            onReset={list.reset}
            selects={[
              {
                name: "app",
                label: t("content:version.field.app"),
                options: APP_KINDS.map((value) => ({
                  value,
                  label: t(`content:version.app.${value}`),
                })),
                width: 140,
              },
              {
                name: "platform",
                label: t("content:version.field.platform"),
                options: APP_PLATFORMS.map((value) => ({
                  value,
                  label: t(`content:version.platform.${value}`),
                })),
                width: 130,
              },
            ]}
            searchFields={[{ value: "version_name", label: t("content:version.search") }]}
          />
        }
        actions={
          user.permissions.includes("app_content.create") && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setDrawer({ open: true, version: null })}
            >
              {t("content:version.register")}
            </Button>
          )
        }
        overlays={
          <AppVersionDrawer
            open={drawer.open}
            version={drawer.version}
            current={current}
            region={region}
            onClose={() => setDrawer((state) => ({ ...state, open: false }))}
          />
        }
      >
        <DataTable<AppVersion>
          label={t("shell:page.appVersions")}
          query={versions}
          columns={columns}
          state={list.state}
          onPage={list.setPage}
          onSort={list.setSort}
          onRowClick={(version) => setDrawer({ open: true, version })}
        />
      </ListPage>
    </Flex>
  );
}

export function AppVersionsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Versions key={region.id} region={region} />;
}
