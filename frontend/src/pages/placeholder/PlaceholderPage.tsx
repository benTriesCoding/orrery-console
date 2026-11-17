// Stand-in for pages that are not built yet. Milestone 1 pages are "coming soon" until their
// phase replaces them (dashboard: Phase 4; vehicles, trip history: Phase 5); Milestone 2
// pages say they come in a later release (requirements Appendix A).
import { CalendarOutlined, ClockCircleOutlined } from "@ant-design/icons";
import { Card, Result } from "antd";

import type { Milestone } from "../../app/navigation";
import { useT } from "../../i18n/useT";

export function PlaceholderPage({ milestone }: { milestone: Milestone }) {
  const { t } = useT();
  const later = milestone === "M2";
  return (
    <Card>
      <Result
        icon={later ? <CalendarOutlined /> : <ClockCircleOutlined />}
        title={t(later ? "shell:placeholder.laterTitle" : "shell:placeholder.title")}
        subTitle={t(later ? "shell:placeholder.laterDescription" : "shell:placeholder.description")}
      />
    </Card>
  );
}
