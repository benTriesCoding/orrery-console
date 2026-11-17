// The stop drawer (FR-LIST-05/06, FR-MAP-07): a new stop placed on the map, or a stop's code,
// name and direction label in each console language (the region's own name first and
// required), call type, category, status, service area and position. Users without the right
// permission, or with a provider that cannot write stops, see it read-only.
// Save sends a new stop whole (POST) or only the changed fields (PATCH).
import { Divider, Flex, Form, Input, InputNumber, Select, Typography } from "antd";
import { useMemo } from "react";

import { useServiceAreas, useStopWrites } from "../../api/queries";
import type { Region, Stop } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { formatContextFor, formatDateTime } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { StopMark } from "../../map/StopMark";
import { nameLanguages } from "./areaForm";
import {
  CALL_TYPES,
  CATEGORIES,
  changedStop,
  languageField,
  NO_AREA,
  STATUSES,
  STOP_FIELDS,
  type StopFormValues,
  stopRules,
  stopValues,
  toStopIn,
} from "./stopForm";

interface StopDrawerProps {
  open: boolean;
  /** The stop shown (kept while the drawer closes); null = a new stop. */
  stop: Stop | null;
  /** A new stop's starting values (where the map was clicked). */
  newValues: StopFormValues | null;
  region: Region;
  /** Codes in use in the region (lower case), for the browser's uniqueness check. */
  usedCodes: ReadonlySet<string>;
  canEdit: boolean;
  /** A new stop was stored: the page selects it. */
  onCreated: (stop: Stop) => void;
  onClose: () => void;
}

export function StopDrawer({
  open,
  stop,
  newValues,
  region,
  usedCodes,
  canEdit,
  onCreated,
  onClose,
}: StopDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<StopFormValues>();
  const writes = useStopWrites(region.id);
  const areas = useServiceAreas(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const otherCodes = useMemo(() => {
    const codes = new Set(usedCodes);
    if (stop) {
      codes.delete(stop.code.toLowerCase());
    }
    return codes;
  }, [usedCodes, stop]);
  const rules = useMemo(() => stopRules(t, region, otherCodes), [t, region, otherCodes]);

  const save = async (values: StopFormValues) => {
    if (!stop) {
      onCreated(await writes.create.mutateAsync(toStopIn(values)));
      return;
    }
    const body = changedStop(stop, values);
    if (Object.keys(body).length > 0) {
      await writes.update.mutateAsync({ id: stop.id, body });
    }
  };

  const title = stop
    ? t("map:stops.title", {
        code: stop.code,
        name: localizedText(stop.name, i18n.language, region.default_locale),
      })
    : t("map:stops.newTitle");
  const languages = nameLanguages(region);
  const languageName = (locale: string) => t(`shell:language.${locale as "en" | "ko"}`);

  return (
    <FormDrawer<StopFormValues>
      open={open}
      title={title}
      form={form}
      initialValues={stop ? stopValues(stop) : (newValues ?? {})}
      fields={STOP_FIELDS}
      onSubmit={save}
      onClose={onClose}
      readOnly={!canEdit}
      width={560}
      below={
        stop ? (
          <>
            <Divider />
            <Typography.Text type="secondary">
              {t("map:stops.changed", { time: formatDateTime(stop.updated_at, ctx) })}
            </Typography.Text>
          </>
        ) : null
      }
    >
      <Form.Item name="code" label={t("map:stops.field.code")} rules={rules.code}>
        <Input maxLength={20} style={{ maxWidth: 200 }} />
      </Form.Item>
      {languages.map((locale) => (
        <Form.Item
          key={`name-${locale}`}
          name={languageField("name", locale)}
          label={t("map:stops.field.nameIn", { language: languageName(locale) })}
          rules={rules[languageField("name", locale)]}
        >
          <Input maxLength={200} />
        </Form.Item>
      ))}
      {languages.map((locale) => (
        <Form.Item
          key={`label-${locale}`}
          name={languageField("direction_label", locale)}
          label={t("map:stops.field.directionIn", { language: languageName(locale) })}
          rules={rules[languageField("direction_label", locale)]}
        >
          <Input maxLength={200} placeholder={t("map:stops.directionHint")} />
        </Form.Item>
      ))}
      <Flex gap={16} wrap>
        <Form.Item
          name="call_type"
          label={t("map:stops.field.callType")}
          style={{ flex: "1 1 200px" }}
        >
          <Select
            options={CALL_TYPES.map((value) => ({
              value,
              label: (
                <Flex align="center" gap={8}>
                  <StopMark kind={value} />
                  {t(`map:stops.callType.${value}`)}
                </Flex>
              ),
            }))}
          />
        </Form.Item>
        <Form.Item
          name="category"
          label={t("map:stops.field.category")}
          style={{ flex: "1 1 140px" }}
        >
          <Select
            options={CATEGORIES.map((value) => ({
              value,
              label: t(`map:stops.category.${value}`),
            }))}
          />
        </Form.Item>
        <Form.Item name="status" label={t("map:stops.field.status")} style={{ flex: "1 1 140px" }}>
          <Select
            options={STATUSES.map((value) => ({ value, label: t(`map:stops.status.${value}`) }))}
          />
        </Form.Item>
      </Flex>
      <Form.Item name="service_area_id" label={t("map:stops.field.area")}>
        <Select
          options={[
            { value: NO_AREA, label: t("map:stops.noArea") },
            ...(areas.data ?? []).map((area) => ({
              value: area.id,
              label: localizedText(area.name, i18n.language, region.default_locale),
            })),
          ]}
        />
      </Form.Item>
      <Flex gap={16} wrap>
        <Form.Item
          name="lat"
          label={t("map:stops.field.lat")}
          rules={rules.lat}
          style={{ flex: "1 1 160px" }}
        >
          <InputNumber step={0.0001} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="lng"
          label={t("map:stops.field.lng")}
          rules={rules.lng}
          style={{ flex: "1 1 160px" }}
          extra={canEdit ? t("map:stops.moveHint") : undefined}
        >
          <InputNumber step={0.0001} style={{ width: "100%" }} />
        </Form.Item>
      </Flex>
    </FormDrawer>
  );
}
