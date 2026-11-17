// The filter bar of a list page (FR-LIST-01): select filters, an optional period with the
// presets Today / 1 week / 1 month / 3 months (region-local dates), and a "DB search" (a
// field choice plus text). Search applies the filters, Enter in any field does the same,
// and Reset clears them. The applied values live in the URL (useListState); the bar shows
// them and keeps unapplied edits to itself.
import { ReloadOutlined, SearchOutlined } from "@ant-design/icons";
import { Button, DatePicker, Flex, Form, Input, Select, Space } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect } from "react";

import { regionToday } from "../../format";
import { useT } from "../../i18n/useT";
import { presetRange, PRESETS } from "./datePresets";
import type { ListSearch, ListState } from "./listState";

export interface FilterOption {
  value: string;
  label: string;
}

export interface SelectFilter {
  /** URL and API parameter name, e.g. "operator_id". */
  name: string;
  label: string;
  options: FilterOption[];
  width?: number;
}

interface FilterBarProps {
  state: ListState;
  onSearch: (search: ListSearch) => void;
  onReset: () => void;
  selects?: SelectFilter[];
  /** Show the period picker; dates are calendar days in this timezone (the region's). */
  period?: { timeZone: string };
  /** The "search in" choices (q_field); without them there is no text search. */
  searchFields?: FilterOption[];
}

interface FormValues {
  filters: Record<string, string | undefined>;
  period?: [Dayjs, Dayjs];
  qField?: string;
  q?: string;
}

const DATE = "YYYY-MM-DD";

function formValues(state: ListState): FormValues {
  return {
    filters: state.filters,
    period:
      state.dateFrom && state.dateTo ? [dayjs(state.dateFrom), dayjs(state.dateTo)] : undefined,
    qField: state.qField ?? "all",
    q: state.q ?? "",
  };
}

export function FilterBar({
  state,
  onSearch,
  onReset,
  selects = [],
  period,
  searchFields,
}: FilterBarProps) {
  const { t } = useT();
  const [form] = Form.useForm<FormValues>();

  // Show the applied values whenever they change (Search, Reset, Back/Forward, a link).
  useEffect(() => {
    form.setFieldsValue(formValues(state));
  }, [form, state]);

  const submit = (values: FormValues) => {
    const [from, to] = values.period ?? [];
    onSearch({
      // Filters the bar does not show (e.g. status tabs) keep their applied values.
      filters: { ...state.filters, ...values.filters },
      dateFrom: from?.format(DATE),
      dateTo: to?.format(DATE),
      q: values.q,
      qField: values.qField === "all" ? undefined : values.qField,
    });
  };

  const today = period ? regionToday(period.timeZone) : undefined;
  const presets = today
    ? PRESETS.map((name) => {
        const range = presetRange(name, today);
        return {
          label: t(`list:preset.${name}`),
          value: [dayjs(range.dateFrom), dayjs(range.dateTo)] as [Dayjs, Dayjs],
        };
      })
    : [];

  return (
    <Form<FormValues>
      form={form}
      layout="inline"
      initialValues={formValues(state)}
      onFinish={submit}
      style={{ rowGap: 12 }}
    >
      {selects.map((select) => (
        <Form.Item key={select.name} name={["filters", select.name]} label={select.label}>
          <Select
            allowClear
            placeholder={t("list:filter.any")}
            options={select.options}
            style={{ width: select.width ?? 160 }}
            aria-label={select.label}
          />
        </Form.Item>
      ))}
      {period && (
        <Form.Item name="period" label={t("list:filter.period")}>
          <DatePicker.RangePicker
            allowClear={false}
            presets={presets}
            format={DATE}
            aria-label={t("list:filter.period")}
          />
        </Form.Item>
      )}
      {searchFields && (
        <Form.Item label={t("list:filter.keyword")}>
          <Space.Compact>
            <Form.Item name="qField" noStyle>
              <Select
                options={[{ value: "all", label: t("list:filter.any") }, ...searchFields]}
                style={{ width: 130 }}
                aria-label={t("list:filter.searchIn")}
              />
            </Form.Item>
            <Form.Item name="q" noStyle>
              <Input
                allowClear
                maxLength={100}
                placeholder={t("list:filter.keywordPlaceholder")}
                style={{ width: 200 }}
                aria-label={t("list:filter.keyword")}
              />
            </Form.Item>
          </Space.Compact>
        </Form.Item>
      )}
      <Form.Item style={{ marginInlineEnd: 0 }}>
        <Flex gap={8}>
          <Button type="primary" htmlType="submit" icon={<SearchOutlined />}>
            {t("list:filter.search")}
          </Button>
          <Button icon={<ReloadOutlined />} onClick={onReset}>
            {t("list:filter.reset")}
          </Button>
        </Flex>
      </Form.Item>
    </Form>
  );
}
