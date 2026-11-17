// Register, edit or read a service suspension (FR-ADM-02): its title; what it pauses (the
// whole region, or chosen service areas, stops or vehicles); which calls (all, on-demand or
// reservations); from which day to which day; and optionally the weekdays and a time window
// on those days. Ended suspensions are history and open read-only, as they do for anyone
// without administration.edit.
import { Checkbox, DatePicker, Flex, Form, Input, Radio, Select, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useMemo } from "react";

import { isApiError } from "../../api/problem";
import { useSuspensionWrites } from "../../api/queries";
import type { Region, ServiceSuspension } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { StatusChip } from "../../components/list/StatusChip";
import { EMPTY_VALUE, formatContextFor, formatDateTime, regionToday } from "../../format";
import { useT } from "../../i18n/useT";
import {
  formField,
  INACTIVE_TYPES,
  MAX_TITLE,
  newSuspensionValues,
  SCOPE_TYPES,
  STATUS_TONES,
  SUSPENSION_FIELDS,
  type SuspensionFormValues,
  suspensionRules,
  suspensionValues,
  type TargetNames,
  toSuspensionIn,
  WEEKDAYS,
} from "./suspensionForm";

const DATE = "YYYY-MM-DD";

/** antd's DatePicker works with Dayjs; the form keeps the plain "YYYY-MM-DD" string. */
const dateProps = {
  getValueProps: (value: string | undefined) => ({ value: value ? dayjs(value, DATE) : null }),
  normalize: (value: Dayjs | null) => (value ? value.format(DATE) : ""),
};

interface SuspensionDrawerProps {
  open: boolean;
  /** The suspension shown; null registers a new one. */
  suspension: ServiceSuspension | null;
  region: Region;
  /** May this user change it (administration.create for a new one, .edit otherwise)? */
  canWrite: boolean;
  /** The region's areas, stops and vehicles, to choose targets by name. */
  names: TargetNames;
  onClose: () => void;
}

export function SuspensionDrawer({
  open,
  suspension,
  region,
  canWrite,
  names,
  onClose,
}: SuspensionDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<SuspensionFormValues>();
  const writes = useSuspensionWrites(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const today = regionToday(region.timezone);
  const rules = useMemo(
    () => suspensionRules(t, today, suspension?.date_from ?? null),
    [t, today, suspension],
  );
  const scopeType = Form.useWatch("scope_type", form) ?? suspension?.scope_type ?? "region";
  const readOnly = !canWrite || suspension?.status === "ended";
  const initialValues = useMemo(
    () => (suspension ? suspensionValues(suspension) : newSuspensionValues(today)),
    [suspension, today],
  );
  const targetOptions =
    scopeType === "region"
      ? []
      : [...names[scopeType].entries()]
          .map(([value, label]) => ({ value, label }))
          .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));

  const save = async (values: SuspensionFormValues) => {
    const body = toSuspensionIn(values);
    try {
      return suspension
        ? await writes.update.mutateAsync({ id: suspension.id, body })
        : await writes.create.mutateAsync(body);
    } catch (error) {
      if (isApiError(error)) {
        for (const fieldError of error.fieldErrors) {
          fieldError.field = formField(fieldError.field); // "target_ids.2" -> "target_ids"
        }
      }
      throw error;
    }
  };

  const title = suspension
    ? t(readOnly ? "admin:suspensions.viewTitle" : "admin:suspensions.editTitle", {
        title: suspension.title,
      })
    : t("admin:suspensions.newTitle");

  return (
    <FormDrawer<SuspensionFormValues>
      open={open}
      width={600}
      title={title}
      form={form}
      initialValues={initialValues}
      fields={SUSPENSION_FIELDS}
      onSubmit={save}
      onValuesChange={(changed) => {
        if (changed.scope_type !== undefined) {
          form.setFieldValue("target_ids", []); // targets of another kind
        }
      }}
      onClose={onClose}
      readOnly={readOnly}
      submitLabel={suspension ? undefined : t("admin:suspensions.register")}
      headerActions={
        suspension && (
          <StatusChip tone={STATUS_TONES[suspension.status]}>
            {t(`admin:suspensions.status.${suspension.status}`)}
          </StatusChip>
        )
      }
      below={
        suspension && (
          <Typography.Paragraph type="secondary" style={{ marginTop: 8 }}>
            {t("admin:suspensions.registeredLine", {
              time: formatDateTime(suspension.created_at, ctx),
              name: suspension.created_by_name ?? EMPTY_VALUE,
            })}
          </Typography.Paragraph>
        )
      }
    >
      {suspension?.status === "ended" && (
        <Typography.Paragraph type="secondary">
          {t("admin:suspensions.endedHint")}
        </Typography.Paragraph>
      )}
      <Form.Item name="title" label={t("admin:suspensions.field.title")} rules={rules.title}>
        <Input maxLength={MAX_TITLE} />
      </Form.Item>
      <Form.Item
        name="inactive_type"
        label={t("admin:suspensions.field.inactiveType")}
        rules={rules.inactive_type}
        extra={t("admin:suspensions.inactiveHint")}
      >
        <Radio.Group
          options={INACTIVE_TYPES.map((value) => ({
            value,
            label: t(`admin:suspensions.inactive.${value}`),
          }))}
        />
      </Form.Item>
      <Form.Item
        name="scope_type"
        label={t("admin:suspensions.field.scopeType")}
        rules={rules.scope_type}
      >
        <Radio.Group
          options={SCOPE_TYPES.map((value) => ({
            value,
            label: t(`admin:suspensions.scope.${value}`),
          }))}
        />
      </Form.Item>
      {scopeType !== "region" && (
        <Form.Item
          name="target_ids"
          label={t(`admin:suspensions.targets.${scopeType}`)}
          rules={rules.target_ids}
          dependencies={["scope_type"]}
        >
          <Select
            mode="multiple"
            allowClear
            optionFilterProp="label"
            options={targetOptions}
            aria-label={t(`admin:suspensions.targets.${scopeType}`)}
          />
        </Form.Item>
      )}
      <Flex gap={16} wrap>
        <Form.Item
          name="date_from"
          label={t("admin:suspensions.field.dateFrom")}
          rules={rules.date_from}
          style={{ minWidth: 200, flex: 1 }}
          {...dateProps}
        >
          <DatePicker format={DATE} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="date_to"
          label={t("admin:suspensions.field.dateTo")}
          rules={rules.date_to}
          dependencies={["date_from"]}
          style={{ minWidth: 200, flex: 1 }}
          {...dateProps}
        >
          <DatePicker format={DATE} style={{ width: "100%" }} />
        </Form.Item>
      </Flex>
      <Form.Item
        name="weekdays"
        label={t("admin:suspensions.field.weekdays")}
        extra={t("admin:suspensions.weekdaysHint")}
      >
        <Checkbox.Group
          options={WEEKDAYS.map((day) => ({
            value: day,
            label: t(`admin:suspensions.weekday.${day}`),
          }))}
        />
      </Form.Item>
      <Flex gap={16} wrap>
        <Form.Item
          name="time_from"
          label={t("admin:suspensions.field.timeFrom")}
          rules={rules.time_from}
          style={{ minWidth: 160, flex: 1 }}
        >
          <Input placeholder="22:00" maxLength={5} />
        </Form.Item>
        <Form.Item
          name="time_to"
          label={t("admin:suspensions.field.timeTo")}
          rules={rules.time_to}
          dependencies={["time_from"]}
          style={{ minWidth: 160, flex: 1 }}
        >
          <Input placeholder="26:00" maxLength={5} />
        </Form.Item>
      </Flex>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {t("admin:suspensions.timeHint")}
      </Typography.Text>
    </FormDrawer>
  );
}
