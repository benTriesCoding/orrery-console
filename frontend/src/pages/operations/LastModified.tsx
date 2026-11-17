// "Last modified" of an operator's operating rules: a Default chip while nothing is stored
// (the requirements 9.1 defaults apply), else the time and the console user who saved them.
import { Typography } from "antd";

import type { OperatorRules } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { EMPTY_VALUE, type FormatContext, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";

export function LastModified({ rules, ctx }: { rules: OperatorRules; ctx: FormatContext }) {
  const { t } = useT();
  if (rules.is_default) {
    return <StatusChip tone="neutral">{t("operations:rules.default")}</StatusChip>;
  }
  return (
    <span>
      {formatDateTime(rules.updated_at, ctx)}
      <Typography.Text type="secondary">
        {" · "}
        {rules.updated_by ? (rules.updated_by_name ?? EMPTY_VALUE) : t("operations:rules.seeded")}
      </Typography.Text>
    </span>
  );
}
