// One figure on a card (requirements 4.3 StatCard): a label, the value, an optional unit line and the
// definition of the figure in a tooltip that opens on hover and on keyboard focus (FR-STAT-03).
// The card's top edge takes an accent colour; the label always names the figure, so the colour
// carries no meaning of its own (NFR-USE-02).
import { InfoCircleOutlined } from "@ant-design/icons";
import { Card, Flex, Tooltip, Typography } from "antd";

interface StatCardProps {
  label: string;
  value: string;
  /** A short line under the value, e.g. a unit ("riders per vehicle"). */
  note?: string;
  /** How the figure is calculated; shown on hover or focus. */
  definition?: string;
  /** Colour of the card's top edge (a theme token value). */
  accent?: string;
}

export function StatCard({ label, value, note, definition, accent }: StatCardProps) {
  const card = (
    <Card
      size="small"
      tabIndex={definition ? 0 : undefined}
      style={{ height: "100%", borderTop: accent ? `3px solid ${accent}` : undefined }}
      styles={{ body: { padding: "12px 16px" } }}
    >
      <Flex vertical gap={2}>
        <Flex align="center" gap={6}>
          <Typography.Text type="secondary">{label}</Typography.Text>
          {definition && (
            <InfoCircleOutlined aria-hidden style={{ fontSize: 12, color: "rgba(0,0,0,0.45)" }} />
          )}
        </Flex>
        <Typography.Text
          strong
          style={{ fontSize: 24, lineHeight: 1.35, fontVariantNumeric: "tabular-nums" }}
        >
          {value}
        </Typography.Text>
        {note && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {note}
          </Typography.Text>
        )}
      </Flex>
    </Card>
  );
  if (!definition) {
    return card;
  }
  return (
    <Tooltip title={definition} trigger={["hover", "focus"]} placement="bottom">
      {card}
    </Tooltip>
  );
}
