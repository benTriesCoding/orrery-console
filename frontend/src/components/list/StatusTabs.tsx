// Status tabs above a table (FR-LIST-07): "All" plus one tab per status. Choosing a tab is
// a filter like any other: it goes into the URL and the list starts again at page 1.
import { Tabs } from "antd";

import { useT } from "../../i18n/useT";

const ALL = "all";

interface StatusTabsProps {
  /** The status filter that is applied; undefined = All. */
  value: string | undefined;
  options: { value: string; label: string }[];
  onChange: (value: string | undefined) => void;
  /** Accessible name of the tab list, e.g. "Status". */
  label: string;
}

export function StatusTabs({ value, options, onChange, label }: StatusTabsProps) {
  const { t } = useT();
  return (
    <Tabs
      aria-label={label}
      size="small"
      activeKey={value ?? ALL}
      items={[
        { key: ALL, label: t("list:tab.all") },
        ...options.map((option) => ({
          key: option.value,
          label: option.label,
        })),
      ]}
      onChange={(key) => onChange(key === ALL ? undefined : key)}
      tabBarStyle={{ marginBottom: 0 }}
    />
  );
}
