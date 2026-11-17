// The service-area drawer (FR-LIST-05/06, FR-MAP-01/03): a new area (Register) or an area's
// name in each console language (the region's own language first and required), kind,
// description, "show on map" and its polygon, drawn on a map (AreaShapeField). Users without
// the right permission, or with a provider that cannot write areas, see it read-only.
// Save sends a new area whole (POST) or only the changed fields (PATCH).
import { Divider, Flex, Form, Input, Select, Switch, Typography } from "antd";
import { useMemo } from "react";

import { useServiceAreas, useServiceAreaWrites } from "../../api/queries";
import type { Region, ServiceArea } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { formatContextFor, formatDateTime } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { AreaMark } from "../../map/AreaMark";
import { AreaShapeField } from "./AreaShapeField";
import {
  AREA_FIELDS,
  AREA_KINDS,
  type AreaFormValues,
  areaRules,
  areaValues,
  changedArea,
  MAX_DESCRIPTION,
  nameField,
  nameLanguages,
  NEW_AREA_VALUES,
  toAreaIn,
} from "./areaForm";

interface AreaDrawerProps {
  open: boolean;
  /** The area shown (kept while the drawer closes); null = a new area (Register). */
  area: ServiceArea | null;
  region: Region;
  canEdit: boolean;
  onClose: () => void;
}

export function AreaDrawer({ open, area, region, canEdit, onClose }: AreaDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<AreaFormValues>();
  const writes = useServiceAreaWrites(region.id);
  const allAreas = useServiceAreas(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const rules = useMemo(() => areaRules(t, region), [t, region]);
  const others = useMemo(
    () => (allAreas.data ?? []).filter((other) => other.id !== area?.id && other.visible_on_map),
    [allAreas.data, area?.id],
  );

  const save = async (values: AreaFormValues) => {
    if (!area) {
      await writes.create.mutateAsync(toAreaIn(values));
      return;
    }
    const body = changedArea(area, values);
    if (Object.keys(body).length > 0) {
      await writes.update.mutateAsync({ id: area.id, body });
    }
  };

  const title = area
    ? t("map:areas.title", { name: localizedText(area.name, i18n.language, region.default_locale) })
    : t("map:areas.newTitle");

  return (
    <FormDrawer<AreaFormValues>
      open={open}
      title={title}
      form={form}
      initialValues={area ? areaValues(area) : NEW_AREA_VALUES}
      fields={AREA_FIELDS}
      onSubmit={save}
      onClose={onClose}
      readOnly={!canEdit}
      width={720}
      below={
        area ? (
          <>
            <Divider />
            <Flex vertical gap={4}>
              <Typography.Text type="secondary">
                {t("map:areas.registered", { time: formatDateTime(area.created_at, ctx) })}
              </Typography.Text>
              <Typography.Text type="secondary">
                {t("map:areas.changed", { time: formatDateTime(area.updated_at, ctx) })}
              </Typography.Text>
            </Flex>
          </>
        ) : null
      }
    >
      <Flex gap={16} wrap>
        {nameLanguages(region).map((locale) => (
          <Form.Item
            key={locale}
            name={nameField(locale)}
            label={t("map:areas.field.nameIn", { language: t(`shell:language.${locale}`) })}
            rules={rules[nameField(locale)]}
            style={{ flex: "1 1 260px" }}
          >
            <Input maxLength={200} />
          </Form.Item>
        ))}
      </Flex>
      <Flex gap={16} wrap>
        <Form.Item
          name="kind"
          label={t("map:areas.field.kind")}
          rules={rules.kind}
          style={{ flex: "1 1 260px" }}
        >
          <Select
            options={AREA_KINDS.map((kind) => ({
              value: kind,
              label: (
                <Flex align="center" gap={8}>
                  <AreaMark kind={kind} />
                  {t(`map:areas.kind.${kind}`)}
                </Flex>
              ),
            }))}
          />
        </Form.Item>
        <Form.Item
          name="visible_on_map"
          label={t("map:areas.field.visible")}
          valuePropName="checked"
          extra={t("map:areas.visibleHint")}
          style={{ flex: "1 1 260px" }}
        >
          <Switch />
        </Form.Item>
      </Flex>
      <Form.Item
        name="description"
        label={t("map:areas.field.description")}
        rules={rules.description}
      >
        <Input.TextArea rows={2} maxLength={MAX_DESCRIPTION} showCount={canEdit} />
      </Form.Item>
      <Form.Item
        name="geometry"
        label={t("map:areas.field.polygon")}
        rules={rules.geometry}
        required={canEdit}
      >
        <AreaShapeField region={region} others={others} disabled={!canEdit} />
      </Form.Item>
    </FormDrawer>
  );
}
