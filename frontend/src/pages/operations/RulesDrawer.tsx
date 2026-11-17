// One operator's operating rules in a drawer (FR-OPS-15): four numbers in the form's units
// (minutes, %, metres or feet) with their ranges, and when and by whom they were last changed.
// Users without operations.edit (or with a provider that cannot store rules) see it read-only.
import { Descriptions, Form, InputNumber } from "antd";
import { useMemo } from "react";

import { useSaveOperatingRules } from "../../api/queries";
import type { OperatorRules, Region } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { formatContextFor } from "../../format";
import { useT } from "../../i18n/useT";
import { LastModified } from "./LastModified";
import {
  RULE_FIELDS,
  ruleLimits,
  type RuleField,
  type RulesFormValues,
  rulesRules,
  rulesValues,
  toRulesIn,
} from "./rulesForm";

interface RulesDrawerProps {
  open: boolean;
  /** The operator's row; kept while the drawer closes. */
  rules: OperatorRules | null;
  region: Region;
  canEdit: boolean;
  onClose: () => void;
}

export function RulesDrawer({ open, rules, region, canEdit, onClose }: RulesDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<RulesFormValues>();
  const save = useSaveOperatingRules(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const unit = region.distance_unit;
  const limits = ruleLimits(unit);
  const formRules = useMemo(() => rulesRules(t, unit), [t, unit]);

  const units: Record<RuleField, string> = {
    max_wait_min: t("operations:rules.unit.minutes"),
    max_detour_pct: "%",
    notice_min: t("operations:rules.unit.minutes"),
    notice_distance: t(
      unit === "mi" ? "operations:rules.unit.feet" : "operations:rules.unit.metres",
    ),
  };

  const submit = async (values: RulesFormValues) => {
    if (rules) {
      await save.mutateAsync({ operatorId: rules.operator_id, body: toRulesIn(values, unit) });
    }
  };

  return (
    <FormDrawer<RulesFormValues>
      open={open}
      title={t("operations:rules.title", { name: rules?.operator_name ?? "" })}
      form={form}
      initialValues={rules ? rulesValues(rules, unit) : {}}
      fields={RULE_FIELDS}
      onSubmit={submit}
      onClose={onClose}
      readOnly={!canEdit}
      below={
        rules && (
          <Descriptions size="small" column={1} style={{ marginTop: 8 }}>
            <Descriptions.Item label={t("operations:rules.field.lastModified")}>
              <LastModified rules={rules} ctx={ctx} />
            </Descriptions.Item>
          </Descriptions>
        )
      }
    >
      {RULE_FIELDS.map((field) => (
        <Form.Item
          key={field}
          name={field}
          label={t("operations:rules.withUnit", {
            label: t(`operations:rules.field.${field}`),
            unit: units[field],
          })}
          rules={formRules[field]}
          extra={t(`operations:rules.hint.${field}`, {
            min: limits[field].min,
            max: limits[field].max,
          })}
        >
          {/* No min/max here: a value out of range shows its message instead of being
              silently changed to the nearest limit. */}
          <InputNumber
            step={limits[field].step}
            precision={limits[field].precision}
            style={{ width: 200 }}
          />
        </Form.Item>
      ))}
    </FormDrawer>
  );
}
