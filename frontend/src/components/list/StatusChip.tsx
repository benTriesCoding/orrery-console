// A status shown as a labelled chip (requirements 14.3): the text always says the status, the colour
// only supports it (NFR-USE-02: never colour alone).
import { Tag } from "antd";
import type { ReactNode } from "react";

export type ChipTone = "positive" | "caution" | "neutral" | "negative";

const TAG_COLORS: Record<ChipTone, string> = {
  positive: "success",
  caution: "warning",
  neutral: "default",
  negative: "error",
};

export function StatusChip({ tone, children }: { tone: ChipTone; children: ReactNode }) {
  return (
    <Tag color={TAG_COLORS[tone]} bordered={false} style={{ marginInlineEnd: 0 }}>
      {children}
    </Tag>
  );
}
