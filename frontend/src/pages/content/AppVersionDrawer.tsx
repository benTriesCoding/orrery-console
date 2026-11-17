// Register an app version, or read a registered one (FR-APP-04): app, platform, version name
// and code, the minimum required code, the download link and release notes. Versions are
// never edited (D-156), so a registered version opens read-only for everyone.
import { Descriptions, Flex, Form, Input, InputNumber, Select, Typography } from "antd";
import { useMemo } from "react";

import { useRegisterAppVersion } from "../../api/queries";
import type { AppVersion, Region } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import {
  APP_KINDS,
  APP_PLATFORMS,
  latestOf,
  newVersionValues,
  RELEASE_NOTES_MAX,
  toVersionIn,
  VERSION_CODE_MAX,
  VERSION_FIELDS,
  type VersionFormValues,
  versionRules,
  versionValues,
} from "./appVersionForm";

interface AppVersionDrawerProps {
  open: boolean;
  /** The version shown (read-only); null registers a new one. */
  version: AppVersion | null;
  /** The latest version of each app and platform, for the code rule and hint. */
  current: readonly AppVersion[];
  region: Region;
  onClose: () => void;
}

export function AppVersionDrawer({
  open,
  version,
  current,
  region,
  onClose,
}: AppVersionDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<VersionFormValues>();
  const register = useRegisterAppVersion(region.id);
  const rules = useMemo(() => versionRules(t, current), [t, current]);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const app = Form.useWatch("app", form) ?? "rider";
  const platform = Form.useWatch("platform", form) ?? "android";
  const latest = latestOf(current, app, platform);
  const readOnly = version !== null;

  const title = version
    ? t("content:version.detailTitle", {
        app: t(`content:version.app.${version.app}`),
        platform: t(`content:version.platform.${version.platform}`),
        name: version.version_name,
      })
    : t("content:version.newTitle");

  return (
    <FormDrawer<VersionFormValues>
      open={open}
      width={560}
      title={title}
      form={form}
      initialValues={version ? versionValues(version) : newVersionValues()}
      fields={VERSION_FIELDS}
      onSubmit={(values) => register.mutateAsync(toVersionIn(values))}
      onClose={onClose}
      readOnly={readOnly}
      submitLabel={t("content:version.register")}
      below={
        version && (
          <Descriptions size="small" column={1} bordered style={{ marginTop: 8 }}>
            <Descriptions.Item label={t("content:version.field.uploaded")}>
              {formatDateTime(version.released_at, ctx)}
            </Descriptions.Item>
            <Descriptions.Item label={t("content:version.field.registeredBy")}>
              {version.created_by_name ?? EMPTY_VALUE}
            </Descriptions.Item>
          </Descriptions>
        )
      }
    >
      {readOnly && (
        <Typography.Paragraph type="secondary">
          {t("content:version.readOnlyHint")}
        </Typography.Paragraph>
      )}
      <Flex gap={16} wrap>
        <Form.Item
          name="app"
          label={t("content:version.field.app")}
          rules={rules.app}
          style={{ minWidth: 160 }}
        >
          <Select
            options={APP_KINDS.map((value) => ({
              value,
              label: t(`content:version.app.${value}`),
            }))}
          />
        </Form.Item>
        <Form.Item
          name="platform"
          label={t("content:version.field.platform")}
          rules={rules.platform}
          style={{ minWidth: 160 }}
        >
          <Select
            options={APP_PLATFORMS.map((value) => ({
              value,
              label: t(`content:version.platform.${value}`),
            }))}
          />
        </Form.Item>
      </Flex>
      <Form.Item
        name="version_name"
        label={t("content:version.field.name")}
        rules={rules.version_name}
      >
        <Input maxLength={20} placeholder="1.4.2" />
      </Form.Item>
      <Flex gap={16} wrap>
        <Form.Item
          name="version_code"
          label={t("content:version.field.code")}
          rules={rules.version_code}
          dependencies={["app", "platform"]}
          extra={
            readOnly
              ? undefined
              : latest
                ? t("content:version.codeHint", { latest: latest.version_code })
                : t("content:version.codeHintFirst")
          }
          style={{ minWidth: 200, flex: 1 }}
        >
          <InputNumber min={1} max={VERSION_CODE_MAX} precision={0} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="min_required_code"
          label={t("content:version.field.minimum")}
          rules={rules.min_required_code}
          dependencies={["version_code"]}
          extra={readOnly ? undefined : t("content:version.minimumHint")}
          style={{ minWidth: 200, flex: 1 }}
        >
          <InputNumber min={1} max={VERSION_CODE_MAX} precision={0} style={{ width: "100%" }} />
        </Form.Item>
      </Flex>
      <Form.Item
        name="download_url"
        label={t("content:version.field.download")}
        rules={rules.download_url}
      >
        <Input inputMode="url" placeholder="https://" maxLength={500} />
      </Form.Item>
      <Form.Item
        name="release_notes"
        label={t("content:version.field.notes")}
        rules={rules.release_notes}
      >
        <Input.TextArea rows={5} maxLength={RELEASE_NOTES_MAX} showCount={!readOnly} />
      </Form.Item>
    </FormDrawer>
  );
}
